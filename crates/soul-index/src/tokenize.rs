//! Text to terms.
//!
//! Both sides of a search go through the same steps:
//!
//! 1. NFKC normalisation, so full-width `ＡＢＣ１２３` and half-width katakana
//!    meet their ordinary forms;
//! 2. Unicode lowercasing;
//! 3. splitting into runs. A run of CJK characters (Han, Hiragana, Katakana,
//!    Hangul) becomes overlapping character bigrams, or the single character
//!    when the run is one character long. A run of other letters and digits
//!    is one term. Everything else — spaces, punctuation, symbols, `_` —
//!    separates runs.
//!
//! Single-character queries: a document also indexes every character of its
//! longer CJK runs as a unigram term. Those extra terms do not count towards
//! the document's length for BM25, so they do not shift length
//! normalisation. A query never produces them — a query run of one CJK
//! character is already that unigram, and a longer query run is matched by
//! its bigrams only.

use unicode_normalization::UnicodeNormalization;

/// The terms a query string produces, in order of appearance.
///
/// This is the query-side tokenizer, exposed so callers can see how a string
/// will be matched. Documents additionally index the unigrams of their longer
/// CJK runs (see the module notes).
pub fn tokenize(text: &str) -> Vec<String> {
    analyse(text, false).primary
}

/// Terms of one document or query.
#[derive(Debug, Default)]
pub(crate) struct Analysed {
    /// Terms that count towards document length.
    pub primary: Vec<String>,
    /// Unigrams of CJK runs longer than one character; documents only.
    pub extra: Vec<String>,
}

pub(crate) fn analyse_document(text: &str) -> Analysed {
    analyse(text, true)
}

fn analyse(text: &str, cjk_unigrams: bool) -> Analysed {
    let normalized = text.nfkc().collect::<String>().to_lowercase();
    let mut out = Analysed::default();
    let mut word = String::new();
    let mut run: Vec<char> = Vec::new();
    for c in normalized.chars() {
        if is_cjk(c) {
            flush_word(&mut word, &mut out);
            run.push(c);
        } else if c.is_alphanumeric() {
            flush_cjk(&mut run, cjk_unigrams, &mut out);
            word.push(c);
        } else {
            flush_word(&mut word, &mut out);
            flush_cjk(&mut run, cjk_unigrams, &mut out);
        }
    }
    flush_word(&mut word, &mut out);
    flush_cjk(&mut run, cjk_unigrams, &mut out);
    out
}

fn flush_word(word: &mut String, out: &mut Analysed) {
    if !word.is_empty() {
        out.primary.push(std::mem::take(word));
    }
}

fn flush_cjk(run: &mut Vec<char>, cjk_unigrams: bool, out: &mut Analysed) {
    match run.len() {
        0 => {}
        1 => out.primary.push(run[0].to_string()),
        _ => {
            out.primary
                .extend(run.windows(2).map(|pair| pair.iter().collect::<String>()));
            if cjk_unigrams {
                out.extra.extend(run.iter().map(char::to_string));
            }
        }
    }
    run.clear();
}

/// Han, Hiragana, Katakana and Hangul, after NFKC.
///
/// Kana punctuation (`゠`, `・`) and the spacing voicing marks are left out so
/// they separate runs like any other punctuation.
fn is_cjk(c: char) -> bool {
    matches!(
        c as u32,
        0x3005 | 0x3007 | 0x3021..=0x3029 | 0x3038..=0x303B // ideographic marks and numerals
            | 0x3041..=0x3096 | 0x309D..=0x309F // Hiragana
            | 0x30A1..=0x30FA | 0x30FC..=0x30FF | 0x31F0..=0x31FF // Katakana
            | 0x1B000..=0x1B16F // Kana supplement and extensions
            | 0x3400..=0x4DBF | 0x4E00..=0x9FFF | 0xF900..=0xFAFF // Han
            | 0x20000..=0x323AF // Han extensions B and later
            | 0x1100..=0x11FF | 0x3131..=0x318E | 0xA960..=0xA97F // Hangul jamo
            | 0xAC00..=0xD7A3 | 0xD7B0..=0xD7FB // Hangul syllables, jamo ext B
    )
}
