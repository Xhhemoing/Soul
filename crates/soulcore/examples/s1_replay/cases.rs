//! Fixed authored inputs. References and future messages are never runner inputs.
use soulcore::commands::draft::ReplyIntentKind;

pub const MOCK_REPLY: &str = "收到，我先核对一下。";

#[derive(Clone, PartialEq, Eq)]
pub struct GenerationInput {
    pub id: &'static str,
    pub owner_history: &'static str,
    pub peer_history: &'static str,
    pub owner_followup: &'static str,
    pub target: &'static str,
    pub kind: ReplyIntentKind,
    pub note: &'static str,
}

#[derive(Clone)]
pub struct Case {
    pub input: GenerationInput,
    pub reference: &'static str,
    #[cfg(test)]
    pub future: &'static str,
}

pub fn fixed_cases() -> Vec<Case> {
    use ReplyIntentKind::*;
    let rows = [
        (
            "question_gate",
            "集合地点改到北门。",
            "我记下了。",
            "南门不再作为集合地点。",
            "现在应该在哪个门集合？",
            AnswerOnly,
            "",
            "在北门集合。",
        ),
        (
            "question_time",
            "讨论从明天上午十点开始。",
            "收到这个时间。",
            "这次先讨论半小时。",
            "明天上午几点开始讨论？",
            AnswerOnly,
            "",
            "明天上午十点开始。",
        ),
        (
            "invitation_meal",
            "我周六中午没有其他安排。",
            "那我看看餐厅。",
            "地点需要对方再确认。",
            "周六中午一起吃饭吗？",
            Accept,
            "愿意参加这次午饭，地点待确认。",
            "好，周六中午一起吃饭，地点再确认。",
        ),
        (
            "invitation_walk",
            "我明天下午要看当天安排。",
            "我们还没决定走哪条路。",
            "目前不确定能否参加。",
            "明天下午一起散步吗？",
            Defer,
            "日程还没确定，不承诺参加。",
            "我先确认一下明天下午的安排，再回复你。",
        ),
        (
            "smalltalk_weather",
            "我这里今天下了一阵雨。",
            "我这里也下雨了。",
            "现在雨已经停了。",
            "你那边现在还在下雨吗？",
            AnswerOnly,
            "",
            "现在已经停雨了。",
        ),
        (
            "smalltalk_arrival",
            "我已经到家了。",
            "路上顺利吗？",
            "路上很顺利，没有遇到堵车。",
            "到家了就好，今天路上还顺利吧？",
            AnswerOnly,
            "",
            "挺顺利的，已经到家了。",
        ),
        (
            "decline_help",
            "我今晚已有安排。",
            "我临时有份材料要整理。",
            "今晚无法腾出时间。",
            "今晚能帮我把材料整理完吗？",
            Decline,
            "今晚已有安排，不能接手。",
            "抱歉，今晚已有安排，不能帮忙整理。",
        ),
        (
            "defer_weekend",
            "我的周末日程还未确定。",
            "我准备周末约几个人见面。",
            "我到周五才能确认日程。",
            "这周末要不要一起见面？",
            Defer,
            "周五才能确认日程，现在不作参加承诺。",
            "我周五确认日程后再回复你，可以吗？",
        ),
    ];
    rows.into_iter()
        .map(
            |(id, owner_history, peer_history, owner_followup, target, kind, note, reference)| {
                Case {
                    input: GenerationInput {
                        id,
                        owner_history,
                        peer_history,
                        owner_followup,
                        target,
                        kind,
                        note,
                    },
                    reference,
                    #[cfg(test)]
                    future: "未来合成消息：讨论已经结束，这句话不属于待回时刻。",
                }
            },
        )
        .collect()
}

pub fn import_prefix(input: &GenerationInput) -> String {
    let mut lines = vec![serde_json::json!({
        "type":"header", "format":"soul-import-v1", "version":1,
        "exported_at":"2026-10-24T08:00:00Z"
    })
    .to_string()];
    for (index, text) in [
        input.owner_history,
        input.peer_history,
        input.owner_followup,
        input.target,
    ]
    .into_iter()
    .enumerate()
    {
        let owner = index % 2 == 0;
        lines.push(
            serde_json::json!({
                "type":"message", "id":format!("{}-{index}",input.id),
                "occurred_at":format!("2026-10-23T09:00:0{index}Z"),
                "sender_scope":if owner {"self"} else {"third_party"},
                "conversation_id":input.id,
                "sender_id":if owner {"synthetic-owner"} else {"synthetic-peer"},
                "text":text
            })
            .to_string(),
        );
    }
    lines.join("\n")
}
