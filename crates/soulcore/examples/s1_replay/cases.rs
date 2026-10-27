//! Fixed authored cases. References and future messages are never runner inputs.
use super::inputs::{self, GenerationInput};

pub const MOCK_REPLY: &str = "收到，我先核对一下。";

#[derive(Clone)]
pub struct Case {
    pub input: GenerationInput,
    pub reference: &'static str,
    #[cfg(test)]
    pub future: &'static str,
}

pub fn fixed_cases() -> Vec<Case> {
    let references = [
        "在北门集合。",
        "明天上午十点开始。",
        "好，周六中午一起吃饭，地点再确认。",
        "我先确认一下明天下午的安排，再回复你。",
        "现在已经停雨了。",
        "挺顺利的，已经到家了。",
        "抱歉，今晚已有安排，不能帮忙整理。",
        "我周五确认日程后再回复你，可以吗？",
    ];
    inputs::fixed_inputs()
        .into_iter()
        .zip(references)
        .map(|(input, reference)| Case {
            input,
            reference,
            #[cfg(test)]
            future: "未来合成消息：讨论已经结束，这句话不属于待回时刻。",
        })
        .collect()
}
