//! EXP-005: compile-time synthetic inputs only. No real-data or endpoint mode.
use std::collections::{BTreeMap, BTreeSet};
use std::fs::OpenOptions;
use std::io::Write;
use std::path::{Path, PathBuf};

use serde::{Deserialize, Serialize};
use soul_policy::{KnownIdentifiers, Redactor};
use unicode_normalization::UnicodeNormalization;

const INPUTS: &str = include_str!("../../../fixtures/synthetic-identifiers/inputs.json");
const GOLD: &str = include_str!("../../../fixtures/synthetic-identifiers/gold.json");
const NAME: &str = "[姓名已占位]";
const ACCOUNT: &str = "[账号已占位]";

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Inputs {
    dataset: String,
    known_names: Vec<String>,
    known_accounts: Vec<String>,
    cases: Vec<Input>,
}

// Algorithms receive this type, never Gold, Category, Variant or expected output.
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Input {
    id: String,
    text: String,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Labels {
    dataset: String,
    cases: Vec<Gold>,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Gold {
    id: String,
    category: Category,
    variant: Variant,
    expected_output: Option<String>,
}

#[derive(Clone, Copy, PartialEq, Eq, PartialOrd, Ord, Deserialize, Serialize)]
#[serde(rename_all = "snake_case")]
enum Category {
    KnownName,
    UnknownName,
    UnknownNickname,
    UnknownOrganization,
    UnknownStreet,
    KnownAccount,
    ShapeAccount,
    OrdinaryWord,
    OrdinaryNumber,
    AmbiguousCue,
}

#[derive(Clone, Copy, PartialEq, Eq, PartialOrd, Ord, Deserialize, Serialize)]
#[serde(rename_all = "snake_case")]
enum Variant {
    Plain,
    Whitespace,
    Fullwidth,
    Combining,
    ZeroWidth,
    WithoutCue,
}

#[derive(Clone, Copy, PartialEq, Eq, PartialOrd, Ord, Serialize)]
#[serde(rename_all = "snake_case")]
enum Method {
    Existing,
    Normalized,
    Contextual,
}
const METHODS: [Method; 3] = [Method::Existing, Method::Normalized, Method::Contextual];

struct MethodOutputs {
    method: Method,
    outputs: Vec<String>,
}

#[derive(Default, Serialize)]
struct Counts {
    positive_cases: usize,
    negative_cases: usize,
    exact_cases: usize,
    false_positive_cases: usize,
}

#[derive(Default, Serialize)]
struct Metrics {
    positive_cases: usize,
    negative_cases: usize,
    existing_exact_cases: usize,
    normalized_exact_cases: usize,
    contextual_exact_cases: usize,
    existing_false_positive_cases: usize,
    normalized_false_positive_cases: usize,
    contextual_false_positive_cases: usize,
}

#[derive(Serialize)]
#[serde(rename_all = "snake_case")]
enum Outcome {
    Exact,
    MissedOrChangedBeyondTarget,
    FalsePositive,
    UnchangedAfterNormalization,
}

#[derive(Serialize)]
struct CaseResult {
    id: String,
    category: Category,
    variant: Variant,
    positive: bool,
    outcomes: BTreeMap<Method, Outcome>,
}

#[derive(Serialize)]
struct Report {
    experiment: &'static str,
    dataset: &'static str,
    scope: &'static str,
    #[serde(flatten)]
    metrics: Metrics,
    by_method: BTreeMap<Method, Counts>,
    by_category: BTreeMap<Category, BTreeMap<Method, Counts>>,
    by_variant: BTreeMap<Variant, BTreeMap<Method, Counts>>,
    cases: Vec<CaseResult>,
    unmeasured: [&'static str; 4],
}

/// Deliberately limited experimental transform, not a production equivalence rule.
/// NFKC; remove U+200B/U+200D/U+2060/U+FEFF; preserve line boundaries;
/// collapse horizontal whitespace, removing it between adjacent Han characters.
fn normalize(text: &str) -> String {
    let chars: Vec<char> = text
        .nfkc()
        .filter(|c| !matches!(c, '\u{200b}' | '\u{200d}' | '\u{2060}' | '\u{feff}'))
        .collect();
    let mut out = String::new();
    let mut index = 0;
    while index < chars.len() {
        if !chars[index].is_whitespace() {
            out.push(chars[index]);
            index += 1;
            continue;
        }
        let start = index;
        while index < chars.len() && chars[index].is_whitespace() {
            index += 1;
        }
        let between_han =
            start > 0 && index < chars.len() && is_han(chars[start - 1]) && is_han(chars[index]);
        if chars[start..index].iter().any(|c| matches!(c, '\n' | '\r')) {
            out.push('\n');
        } else if !between_han {
            out.push(' ');
        }
    }
    out
}

fn is_han(c: char) -> bool {
    matches!(c, '\u{3400}'..='\u{4dbf}' | '\u{4e00}'..='\u{9fff}')
}

fn identifiers(inputs: &Inputs, normalized: bool) -> KnownIdentifiers {
    let mut known = KnownIdentifiers::new();
    for value in &inputs.known_names {
        if normalized {
            known.add_name(&normalize(value));
        } else {
            known.add_name(value);
        }
    }
    for value in &inputs.known_accounts {
        if normalized {
            known.add_account(&normalize(value));
        } else {
            known.add_account(value);
        }
    }
    known
}

/// Fixed generic cue grammar, chosen before comparison. Values stay in memory.
/// Ambiguous phrases are intentionally not excluded by fixture-specific lists.
fn add_context_candidates(text: &str, known: &mut KnownIdentifiers) {
    for cue in ["姓名:", "联系人:", "昵称:", "机构:", "单位:", "地址:"] {
        for (_, rest) in text.match_indices(cue).map(|(start, _)| {
            let end = start + cue.len();
            (start, &text[end..])
        }) {
            let value = rest
                .split(['，', ',', '。', ';', '；', '!', '！', '?', '？', '\n'])
                .next()
                .unwrap_or("")
                .trim();
            let length = value.chars().count();
            if (2..=40).contains(&length) && value.chars().any(char::is_alphabetic) {
                // The existing scanner owns replacement; this helper only proposes labels.
                known.add_name(value);
            }
        }
    }
}

fn run_method(method: Method, inputs: &Inputs) -> MethodOutputs {
    let base_known = identifiers(inputs, method != Method::Existing);
    let outputs = inputs
        .cases
        .iter()
        .map(|input| match method {
            Method::Existing => Redactor::new(base_known.clone()).scrub_identifiers(&input.text),
            Method::Normalized => {
                Redactor::new(base_known.clone()).scrub_identifiers(&normalize(&input.text))
            }
            Method::Contextual => {
                let text = normalize(&input.text);
                let mut known = base_known.clone();
                add_context_candidates(&text, &mut known);
                Redactor::new(known).scrub_identifiers(&text)
            }
        })
        .collect();
    MethodOutputs { method, outputs }
}

fn matches_positive_redaction(input: &str, expected: &str, actual: &str) -> bool {
    let expected = normalize(expected);
    // A fixture whose target vanished only through normalization cannot count.
    expected != normalize(input) && normalize(actual) == expected
}

fn changes_negative_input(input: &str, actual: &str) -> bool {
    normalize(actual) != normalize(input)
}

fn valid_id(id: &str) -> bool {
    id.strip_prefix("DS006-")
        .is_some_and(|tail| tail.len() == 3 && tail.bytes().all(|byte| byte.is_ascii_digit()))
}

fn validate_inputs(inputs: &Inputs) -> Result<(), &'static str> {
    let ids: BTreeSet<&str> = inputs.cases.iter().map(|case| case.id.as_str()).collect();
    if inputs.dataset != "DS-006"
        || inputs.cases.len() < 40
        || ids.len() != inputs.cases.len()
        || ids.iter().any(|id| !valid_id(id))
        || inputs.cases.iter().any(|case| case.text.is_empty())
    {
        return Err("embedded synthetic input structure is invalid");
    }
    Ok(())
}

fn validate_labels(inputs: &Inputs, labels: &Labels) -> Result<(), &'static str> {
    let input_ids: BTreeSet<&str> = inputs.cases.iter().map(|case| case.id.as_str()).collect();
    let label_ids: BTreeSet<&str> = labels.cases.iter().map(|case| case.id.as_str()).collect();
    if labels.dataset != "DS-006"
        || input_ids != label_ids
        || label_ids.len() != labels.cases.len()
        || !labels
            .cases
            .iter()
            .any(|case| case.expected_output.is_none())
    {
        return Err("embedded synthetic gold structure is invalid");
    }
    for case in &labels.cases {
        if let Some(expected) = &case.expected_output {
            let placeholders = expected.matches(NAME).count() + expected.matches(ACCOUNT).count();
            if placeholders != 1 {
                return Err("synthetic positive must have exactly one target placeholder");
            }
        }
    }
    Ok(())
}

fn add_counts(counts: &mut Counts, positive: bool, hit: bool) {
    if positive {
        counts.positive_cases += 1;
        counts.exact_cases += usize::from(hit);
    } else {
        counts.negative_cases += 1;
        counts.false_positive_cases += usize::from(hit);
    }
}

fn evaluate_outputs(
    inputs: &Inputs,
    labels: &Labels,
    outputs: &[MethodOutputs],
) -> Result<Report, &'static str> {
    validate_labels(inputs, labels)?;
    let labels: BTreeMap<&str, &Gold> = labels
        .cases
        .iter()
        .map(|gold| (gold.id.as_str(), gold))
        .collect();
    let mut report = Report {
        experiment: "EXP-005",
        dataset: "DS-006",
        scope: "single_target_synthetic_only_not_anonymization_assurance",
        metrics: Metrics::default(),
        by_method: BTreeMap::new(),
        by_category: BTreeMap::new(),
        by_variant: BTreeMap::new(),
        cases: Vec::new(),
        unmeasured: [
            "real_world_identifier_recall",
            "real_world_false_positives",
            "author_processing_time",
            "reply_quality",
        ],
    };
    if outputs.len() != METHODS.len()
        || outputs
            .iter()
            .map(|run| run.method)
            .collect::<BTreeSet<_>>()
            != METHODS.into_iter().collect::<BTreeSet<_>>()
        || outputs
            .iter()
            .any(|run| run.outputs.len() != inputs.cases.len())
    {
        return Err("method output coverage is incomplete");
    }
    for (index, input) in inputs.cases.iter().enumerate() {
        let gold = labels[input.id.as_str()];
        let positive = gold.expected_output.is_some();
        report.metrics.positive_cases += usize::from(positive);
        report.metrics.negative_cases += usize::from(!positive);
        let mut result = CaseResult {
            id: input.id.clone(),
            category: gold.category,
            variant: gold.variant,
            positive,
            outcomes: BTreeMap::new(),
        };
        for run in outputs {
            let actual = &run.outputs[index];
            let hit = match &gold.expected_output {
                Some(expected) => matches_positive_redaction(&input.text, expected, actual),
                None => changes_negative_input(&input.text, actual),
            };
            add_counts(
                report.by_method.entry(run.method).or_default(),
                positive,
                hit,
            );
            add_counts(
                report
                    .by_category
                    .entry(gold.category)
                    .or_default()
                    .entry(run.method)
                    .or_default(),
                positive,
                hit,
            );
            add_counts(
                report
                    .by_variant
                    .entry(gold.variant)
                    .or_default()
                    .entry(run.method)
                    .or_default(),
                positive,
                hit,
            );
            result.outcomes.insert(
                run.method,
                match (positive, hit) {
                    (true, true) => Outcome::Exact,
                    (true, false) => Outcome::MissedOrChangedBeyondTarget,
                    (false, true) => Outcome::FalsePositive,
                    (false, false) => Outcome::UnchangedAfterNormalization,
                },
            );
        }
        report.cases.push(result);
    }
    for (method, counts) in &report.by_method {
        match method {
            Method::Existing => {
                report.metrics.existing_exact_cases = counts.exact_cases;
                report.metrics.existing_false_positive_cases = counts.false_positive_cases;
            }
            Method::Normalized => {
                report.metrics.normalized_exact_cases = counts.exact_cases;
                report.metrics.normalized_false_positive_cases = counts.false_positive_cases;
            }
            Method::Contextual => {
                report.metrics.contextual_exact_cases = counts.exact_cases;
                report.metrics.contextual_false_positive_cases = counts.false_positive_cases;
            }
        }
    }
    Ok(report)
}

fn output_path(args: impl Iterator<Item = String>) -> Result<PathBuf, &'static str> {
    let args: Vec<String> = args.collect();
    if args.len() != 2 || args[0] != "--output" {
        return Err("usage: identifier_discovery_compare --output <new-absolute-json-file>");
    }
    let path = PathBuf::from(&args[1]);
    if !path.is_absolute()
        || path.extension().is_none_or(|ext| ext != "json")
        || path.parent().is_none_or(|parent| !parent.is_dir())
        || path.file_name().is_none()
    {
        return Err("output must be a new absolute .json file with an existing parent directory");
    }
    Ok(path)
}

fn write_report(path: &Path, report: &Report) -> Result<(), &'static str> {
    // Serialize only this allowlisted report type, never inputs, gold or candidate strings.
    let mut bytes = serde_json::to_vec_pretty(report).map_err(|_| "report serialization failed")?;
    bytes.push(b'\n');
    let mut file = OpenOptions::new()
        .write(true)
        .create_new(true)
        .open(path)
        .map_err(|_| "cannot create new report; existing files are never overwritten")?;
    file.write_all(&bytes).map_err(|_| "report write failed")?;
    file.sync_all().map_err(|_| "report sync failed")
}

fn run() -> Result<(), &'static str> {
    let path = output_path(std::env::args().skip(1))?;
    let inputs: Inputs =
        serde_json::from_str(INPUTS).map_err(|_| "embedded synthetic inputs are invalid")?;
    validate_inputs(&inputs)?;
    // Critical separation: finish every candidate output before deserializing any gold.
    let outputs: Vec<MethodOutputs> = METHODS
        .into_iter()
        .map(|method| run_method(method, &inputs))
        .collect();
    let labels: Labels =
        serde_json::from_str(GOLD).map_err(|_| "embedded synthetic gold is invalid")?;
    let report = evaluate_outputs(&inputs, &labels, &outputs)?;
    write_report(&path, &report)
}

fn main() {
    if let Err(message) = run() {
        eprintln!("{message}");
        std::process::exit(1);
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn normalization_alone_is_not_a_successful_redaction() {
        assert!(!matches_positive_redaction(
            "姓名：Ａｌｅｘ。",
            "姓名：[姓名]。",
            "姓名:Alex。"
        ));
        assert!(!matches_positive_redaction(
            "姓名：Ａｌｅｘ。",
            "姓名:Alex。",
            "姓名:Alex。"
        ));
    }

    #[test]
    fn partial_mask_and_whole_sentence_removal_are_not_exact() {
        let input = "昵称：星河旅人；明天见。";
        let expected = "昵称：[姓名]；明天见。";
        assert!(!matches_positive_redaction(
            input,
            expected,
            "昵称：[姓名]旅人；明天见。"
        ));
        assert!(!matches_positive_redaction(input, expected, ""));
        assert!(matches_positive_redaction(input, expected, expected));
        assert!(!matches_positive_redaction(input, expected, "[姓名]"));
    }

    #[test]
    fn negatives_count_scrubbing_but_not_normalization_as_false_positives() {
        assert!(!changes_negative_input(
            "预算：４５０００。",
            "预算:45000。"
        ));
        assert!(changes_negative_input("预算：45000。", "预算：[账号]。"));
    }

    #[test]
    fn normalization_folds_only_the_documented_spacing_and_unicode() {
        assert_eq!(
            normalize("姓　名：Le\u{0301}na\u{200b}； A  B"),
            "姓名:Léna; A B"
        );
    }

    #[test]
    fn report_rejects_missing_method_output_instead_of_shrinking_the_denominator() {
        let inputs: Inputs = serde_json::from_str(INPUTS).unwrap();
        let labels: Labels = serde_json::from_str(GOLD).unwrap();
        assert!(evaluate_outputs(&inputs, &labels, &[]).is_err());
    }

    #[test]
    fn output_refuses_existing_file_and_does_not_replace_its_contents() {
        let dir = tempfile::tempdir().unwrap();
        let path = dir.path().join("existing.json");
        std::fs::write(&path, b"preserve").unwrap();
        let inputs: Inputs = serde_json::from_str(INPUTS).unwrap();
        let outputs: Vec<_> = METHODS
            .into_iter()
            .map(|method| run_method(method, &inputs))
            .collect();
        let labels: Labels = serde_json::from_str(GOLD).unwrap();
        let report = evaluate_outputs(&inputs, &labels, &outputs).unwrap();
        assert!(write_report(&path, &report).is_err());
        assert_eq!(std::fs::read(&path).unwrap(), b"preserve");
        // No input body, dictionary or candidate may become an output field/value.
        let json = serde_json::to_string(&report).unwrap();
        for value in inputs
            .known_names
            .iter()
            .chain(inputs.known_accounts.iter())
            .chain(inputs.cases.iter().map(|case| &case.text))
        {
            assert!(!json.contains(value));
        }
    }

    #[test]
    fn cli_has_no_external_input_or_real_mode() {
        assert!(output_path(["--input".into(), "anything.json".into()].into_iter()).is_err());
        assert!(output_path(["--real".into(), "anything.json".into()].into_iter()).is_err());
        assert!(output_path(["--output".into(), "relative.json".into()].into_iter()).is_err());
    }
}
