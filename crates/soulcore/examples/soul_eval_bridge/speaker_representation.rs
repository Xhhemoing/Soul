//! Optional EXP-009 labels: local source IDs are remapped before composition.
use super::{Aliases, HistoryMessage, Request};
use serde_json::Value;
use std::collections::{BTreeMap, BTreeSet};

pub(super) fn ensure_supported(request: &Request) -> Result<(), &'static str> {
    if request.payload.get("speaker_ids").is_some()
        && (request.operation != "draft" || request.variant != "V3")
    {
        return Err("speaker_representation_not_supported");
    }
    Ok(())
}

pub(super) fn remap(
    request: &Request,
    context: &[HistoryMessage],
    aliases: &Aliases,
) -> Result<Option<BTreeMap<String, String>>, &'static str> {
    let Some(raw) = request.payload.get("speaker_ids") else {
        return Ok(None);
    };
    ensure_supported(request)?;
    let map = raw.as_object().ok_or("invalid_speaker_map")?;
    let ids: BTreeSet<_> = context.iter().map(|message| &message.message_id).collect();
    // A filtered future ID is an extra key, never silently dropped. Repeated
    // context IDs cannot be covered unambiguously by a JSON object either.
    if map.len() != context.len() || ids.len() != context.len() {
        return Err("invalid_speaker_map");
    }
    let mut remapped = BTreeMap::new();
    for id in ids {
        let label = map
            .get(id)
            .and_then(Value::as_str)
            .ok_or("invalid_speaker_map")?;
        let alias = aliases.forward.get(id).ok_or("invalid_speaker_map")?;
        remapped.insert(alias.clone(), label.to_owned());
    }
    Ok(Some(remapped))
}
