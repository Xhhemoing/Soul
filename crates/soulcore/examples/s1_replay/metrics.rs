//! Descriptive reference comparisons, never human judgments or quality scores.
//!
//! Length/edit units are Unicode scalar values. Sentences split at 。！？!?；;
//! and newlines; adjacent delimiters have no empty sentence, a nonempty tail
//! counts once. Tone Jaccard uses the presence set of 嗯哦啊呀呢吧嘛哈啦哎唉诶呗喔.
//! Emoji frequency counts only the listed scalar set, not grapheme clusters or
//! the complete Unicode emoji repertoire. Frequency delta is absolute; sentence
//! delta is signed output minus reference. Edit distance is Levenshtein divided
//! by max(lengths), capped before work, never by silently truncating input.
use serde::Serialize;
use std::collections::BTreeSet;

const TONE: &str = "嗯哦啊呀呢吧嘛哈啦哎唉诶呗喔";
const EMOJI: &str = "😀😃😄😁😆😅😂🙂🙃😉😊😍😘😎🤔😢😭😡👍👎🙏🎉❤🤝💪✅❌";
const MAX_CHARS: usize = 20_000;
const MAX_CELLS: usize = 25_000_000;

#[derive(Serialize)]
pub struct Metric {
    pub value: Option<f64>,
    pub missing_reason: Option<&'static str>,
}
impl Metric {
    fn known(value: f64) -> Self {
        Self {
            value: Some(value),
            missing_reason: None,
        }
    }
    fn missing(reason: &'static str) -> Self {
        Self {
            value: None,
            missing_reason: Some(reason),
        }
    }
}

#[derive(Serialize)]
pub struct AutoMetrics {
    pub output_chars: usize,
    pub reference_chars: usize,
    pub char_ratio: Metric,
    pub sentence_count_delta: i64,
    pub tone_jaccard: Metric,
    pub emoji_frequency_delta: Metric,
    pub normalized_edit_distance: Metric,
    pub has_pending_marker: bool,
}

pub fn compare(output: &str, reference: &str) -> AutoMetrics {
    let left: Vec<char> = output.chars().collect();
    let right: Vec<char> = reference.chars().collect();
    let tone_set = |text: &str| {
        text.chars()
            .filter(|c| TONE.contains(*c))
            .collect::<BTreeSet<_>>()
    };
    let a = tone_set(output);
    let b = tone_set(reference);
    let union = a.union(&b).count();
    let emoji_frequency_delta = if left.is_empty() || right.is_empty() {
        Metric::missing("empty_output_or_reference")
    } else {
        let frequency = |text: &[char]| {
            text.iter().filter(|c| EMOJI.contains(**c)).count() as f64 / text.len() as f64
        };
        Metric::known((frequency(&left) - frequency(&right)).abs())
    };
    AutoMetrics {
        output_chars: left.len(),
        reference_chars: right.len(),
        char_ratio: if right.is_empty() {
            Metric::missing("empty_reference")
        } else {
            Metric::known(left.len() as f64 / right.len() as f64)
        },
        sentence_count_delta: sentences(output) - sentences(reference),
        tone_jaccard: if union == 0 {
            Metric::missing("empty_union")
        } else {
            Metric::known(a.intersection(&b).count() as f64 / union as f64)
        },
        emoji_frequency_delta,
        normalized_edit_distance: edit_distance(&left, &right),
        has_pending_marker: output.contains("【待补："),
    }
}

fn sentences(text: &str) -> i64 {
    text.split(['。', '！', '？', '!', '?', '；', ';', '\n', '\r'])
        .filter(|part| !part.trim().is_empty())
        .count() as i64
}

fn edit_distance(a: &[char], b: &[char]) -> Metric {
    let denominator = a.len().max(b.len());
    if denominator == 0 {
        return Metric::missing("empty_denominator");
    }
    if denominator > MAX_CHARS {
        return Metric::missing("input_limit");
    }
    if a.len().saturating_mul(b.len()) > MAX_CELLS {
        return Metric::missing("work_limit");
    }
    let mut previous: Vec<usize> = (0..=b.len()).collect();
    let mut current = vec![0; b.len() + 1];
    for (i, left) in a.iter().enumerate() {
        current[0] = i + 1;
        for (j, right) in b.iter().enumerate() {
            current[j + 1] = (previous[j + 1] + 1)
                .min(current[j] + 1)
                .min(previous[j] + usize::from(left != right));
        }
        std::mem::swap(&mut previous, &mut current);
    }
    Metric::known(previous[b.len()] as f64 / denominator as f64)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn empty_and_bounded_reference_metrics_are_missing_not_zero_or_truncated() {
        let empty = compare("", "");
        assert_eq!(empty.char_ratio.missing_reason, Some("empty_reference"));
        assert_eq!(empty.tone_jaccard.missing_reason, Some("empty_union"));
        assert_eq!(
            empty.normalized_edit_distance.missing_reason,
            Some("empty_denominator")
        );
        assert_eq!(compare("😀", "a").normalized_edit_distance.value, Some(1.0));
        assert_eq!(compare("aa", "a").char_ratio.value, Some(2.0));
        assert_eq!(
            compare(&"a".repeat(20_001), "a")
                .normalized_edit_distance
                .missing_reason,
            Some("input_limit")
        );
        assert_eq!(
            compare(&"a".repeat(5_001), &"a".repeat(5_000))
                .normalized_edit_distance
                .missing_reason,
            Some("work_limit")
        );
        let markers = compare("嗯。你好！【待补：时间】", "嗯。嗯。");
        assert_eq!(markers.tone_jaccard.value, Some(1.0));
        assert_eq!(markers.sentence_count_delta, 1);
        assert!(markers.has_pending_marker);
    }
}
