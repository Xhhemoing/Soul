//! Explicit current-user intent is separate from historical ownership.
use serde::{Deserialize, Deserializer};

#[derive(Debug, Clone, Copy, PartialEq, Eq, Deserialize, Default)]
#[serde(rename_all = "snake_case")]
pub enum ReplyIntentKind {
    Accept,
    Decline,
    Defer,
    #[default]
    AnswerOnly,
    Custom,
}

#[derive(Clone, PartialEq, Eq, Default)]
pub struct ReplyIntent {
    kind: ReplyIntentKind,
    note: String,
}
impl std::fmt::Debug for ReplyIntent {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.debug_struct("ReplyIntent")
            .field("kind", &self.kind)
            .finish_non_exhaustive()
    }
}
#[derive(Debug, Clone, Copy, PartialEq, Eq, thiserror::Error)]
pub enum ReplyIntentError {
    #[error("补充事实最多60个字符，未截断；请缩短后重新准备。")]
    NoteTooLong,
    #[error("自定义意图需要填写非空的补充事实。")]
    CustomNoteRequired,
}
impl ReplyIntent {
    pub fn new(kind: ReplyIntentKind, note: impl Into<String>) -> Result<Self, ReplyIntentError> {
        let note = note.into().trim().to_owned();
        if note.chars().count() > 60 {
            return Err(ReplyIntentError::NoteTooLong);
        }
        if kind == ReplyIntentKind::Custom && note.is_empty() {
            return Err(ReplyIntentError::CustomNoteRequired);
        }
        Ok(Self { kind, note })
    }
    pub fn kind(&self) -> ReplyIntentKind {
        self.kind
    }
    pub fn note(&self) -> &str {
        &self.note
    }
    pub(crate) fn material(&self, redacted_note: &str) -> String {
        let (kind, stance) = match self.kind {
            ReplyIntentKind::Accept => ("accept", "接受这次邀请或请求，不额外扩展承诺。"),
            ReplyIntentKind::Decline => ("decline", "明确婉拒这次邀请或请求，不擅自接受。"),
            ReplyIntentKind::Defer => (
                "defer",
                "暂缓答复或决定，不作确定承诺；只表达本次暂不定，不自行安排查日程、稍后回复或另约时间。",
            ),
            ReplyIntentKind::AnswerOnly => (
                "answer_only",
                "只回答问题，不做新承诺。已给出的相关事实直接使用；真正缺少本人必要事实时，保留【待补：具体缺口】，不把资料缺失写成‘我不确定’‘我不知道’或其他本人状态；只针对对方掌握且真正阻止本次回答的必要信息简短澄清，不泛问背景。",
            ),
            ReplyIntentKind::Custom => (
                "custom",
                "依据本次补充事实起草自定义回复，不补写未经明确说明的立场或承诺。",
            ),
        };
        format!(
            "【本次明确回复意图】\nkind: {kind}\n立场：{stance}\n补充事实（不得覆盖上述立场）：{}",
            if redacted_note.is_empty() {
                "未补充"
            } else {
                redacted_note
            }
        )
    }
}
impl<'de> Deserialize<'de> for ReplyIntent {
    fn deserialize<D: Deserializer<'de>>(deserializer: D) -> Result<Self, D::Error> {
        #[derive(Deserialize)]
        #[serde(deny_unknown_fields)]
        struct Input {
            #[serde(default)]
            kind: ReplyIntentKind,
            #[serde(default)]
            note: String,
        }
        let input = Input::deserialize(deserializer)
            .map_err(|_| <D::Error as serde::de::Error>::custom("回复意图格式无效。"))?;
        Self::new(input.kind, input.note).map_err(serde::de::Error::custom)
    }
}
