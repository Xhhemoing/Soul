//! Endpoint settings persist independently of consent, capabilities and work.
//! Ciphertext lives in the same atomic configuration record as its origin.
use super::{ConfigFileError, Session, SessionRefusal, StoredConfig};
use crate::commands::shell::{ConfigSnapshot, EndpointSnapshot, LLM_ENDPOINT_SAVED_NOTICE};
use serde::{Deserialize, Serialize};
use soul_policy::e1::{BearerKey, EndpointTransport};
use soul_policy::net_guard::{EgressConfig, NetGuard, Origin};
use soul_policy::ReasonCode;

#[derive(Debug, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct EndpointConfiguration {
    pub url: String,
    pub model: String,
    #[serde(default = "default_timeout")]
    pub timeout_secs: u64,
    pub key_update: EndpointKeyUpdate,
}

fn default_timeout() -> u64 {
    30
}

#[derive(Debug, Deserialize)]
#[serde(tag = "action", rename_all = "snake_case", deny_unknown_fields)]
pub enum EndpointKeyUpdate {
    Keep,
    Replace { value: BearerKey },
    Clear,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct StoredEndpoint {
    pub origin: String,
    pub model: String,
    #[serde(default = "default_timeout")]
    pub timeout_secs: u64,
    pub protected_key: Option<Vec<u8>>,
}

fn refused(explanation: &str) -> SessionRefusal {
    SessionRefusal {
        reason_code: ReasonCode::Routine.as_str().to_owned(),
        explanation: explanation.to_owned(),
    }
}

fn entropy(origin: &str) -> Vec<u8> {
    format!("Soul/E1/bearer/v1/{origin}").into_bytes()
}

impl StoredEndpoint {
    fn transport(&self) -> Result<(NetGuard, EndpointTransport), SessionRefusal> {
        let origin =
            Origin::parse(&self.origin).map_err(|_| refused("保存的端点地址无效，请重新配置。"))?;
        if origin.to_string() != self.origin
            || self.model.trim().is_empty()
            || self.model.len() > 200
            || self.model.chars().any(char::is_control)
        {
            return Err(refused("保存的端点设置无效，请重新配置。"));
        }
        let key = self
            .protected_key
            .as_ref()
            .map(|blob| {
                let bytes = soul_win_dpapi::unprotect(blob, &entropy(&self.origin))
                    .map_err(|_| refused("无法解密保存的端点密钥，请重新填写或清除密钥。"))?;
                let text = std::str::from_utf8(&bytes)
                    .map_err(|_| refused("保存的端点密钥无效，请重新填写或清除密钥。"))?;
                BearerKey::new(text.to_owned()).map_err(refused)
            })
            .transpose()?;
        let guard = NetGuard::new(
            EgressConfig::with_user_endpoint(&self.origin)
                .map_err(|_| refused("保存的端点地址无效，请重新配置。"))?,
        );
        let transport = EndpointTransport::new(origin, self.timeout_secs, key).map_err(refused)?;
        Ok((guard, transport))
    }

    pub(super) fn snapshot(&self) -> EndpointSnapshot {
        EndpointSnapshot {
            // A malformed file must not expose a credential-bearing URL.
            origin: Origin::parse(&self.origin)
                .map(|origin| origin.to_string())
                .unwrap_or_default(),
            model: self.model.clone(),
            timeout_secs: self.timeout_secs,
            key_configured: self.protected_key.is_some(),
        }
    }
}

impl Session {
    /// Dedicated fresh lab hosts keep the bearer only in EndpointTransport.
    /// StoredEndpoint carries metadata only: key_configured means a key was
    /// saved, so it remains false here. Later ordinary settings saves cannot
    /// serialize this bearer, and reopening cannot restore it.
    #[cfg(feature = "local-validation")]
    pub fn configure_ephemeral_user_endpoint(
        &mut self,
        configuration: EndpointConfiguration,
    ) -> Result<ConfigSnapshot, SessionRefusal> {
        if self.stored_endpoint.is_some() || self.config.llm_endpoint.is_some() {
            return Err(refused("临时端点只用于尚未配置端点的新会话。"));
        }
        let origin = Origin::parse(&configuration.url).map_err(|_| SessionRefusal {
            reason_code: ReasonCode::EgressTargetUnparsable.as_str().to_owned(),
            explanation: super::ENDPOINT_UNPARSABLE_NOTICE.to_owned(),
        })?;
        let model = configuration.model.trim().to_owned();
        if model.is_empty() || model.len() > 200 || model.chars().any(char::is_control) {
            return Err(refused(
                "请填写有效的模型名称（1 到 200 字节，不含控制字符）。",
            ));
        }
        if !(1..=120).contains(&configuration.timeout_secs) {
            return Err(refused("超时需要在 1 到 120 秒之间。"));
        }
        let key = match configuration.key_update {
            EndpointKeyUpdate::Replace { value } => Some(value),
            EndpointKeyUpdate::Clear => None,
            EndpointKeyUpdate::Keep => return Err(refused("临时新会话没有可继承的密钥。")),
        };
        let canonical = origin.to_string();
        let guard = NetGuard::new(
            EgressConfig::with_user_endpoint(&canonical).map_err(|_| refused("端点设置无效。"))?,
        );
        let transport =
            EndpointTransport::new(origin, configuration.timeout_secs, key).map_err(refused)?;
        // All fallible validation precedes publication. No DPAPI/protect or
        // configuration persistence is used by this separate lab-only path.
        self.invalidate_drafts();
        self.policy.configure_endpoint(guard, transport);
        self.draft.set_model(model.clone());
        self.config.llm_endpoint = Some(canonical.clone());
        self.stored_endpoint = Some(StoredEndpoint {
            origin: canonical,
            model,
            timeout_secs: configuration.timeout_secs,
            protected_key: None,
        });
        Ok(self.snapshot())
    }

    /// Validate and protect first, commit the entire file, then publish. A
    /// failed DPAPI call or atomic write cannot switch the live destination.
    pub fn configure_user_endpoint(
        &mut self,
        configuration: EndpointConfiguration,
    ) -> Result<ConfigSnapshot, SessionRefusal> {
        let origin = Origin::parse(&configuration.url)
            .map_err(|_| SessionRefusal {
                reason_code: ReasonCode::EgressTargetUnparsable.as_str().to_owned(),
                explanation: super::ENDPOINT_UNPARSABLE_NOTICE.to_owned(),
            })?
            .to_string();
        let model = configuration.model.trim().to_owned();
        if model.is_empty() || model.len() > 200 || model.chars().any(char::is_control) {
            return Err(refused(
                "请填写有效的模型名称（1 到 200 字节，不含控制字符）。",
            ));
        }
        if !(1..=120).contains(&configuration.timeout_secs) {
            return Err(refused("超时需要在 1 到 120 秒之间。"));
        }
        let protected_key = match configuration.key_update {
            EndpointKeyUpdate::Keep => match &self.stored_endpoint {
                Some(previous) if previous.origin != origin && previous.protected_key.is_some() => {
                    return Err(refused("更换端点时，请明确填写新密钥或清除旧密钥。"))
                }
                Some(previous) if previous.origin == origin => previous.protected_key.clone(),
                _ => None,
            },
            EndpointKeyUpdate::Clear => None,
            EndpointKeyUpdate::Replace { value } => Some(
                soul_win_dpapi::protect(value.expose().as_bytes(), &entropy(&origin)).map_err(
                    |_| refused("此系统无法使用 Windows DPAPI 保存端点密钥；设置未更改。"),
                )?,
            ),
        };
        let endpoint = StoredEndpoint {
            origin,
            model,
            timeout_secs: configuration.timeout_secs,
            protected_key,
        };
        let (guard, transport) = endpoint.transport()?;
        self.persist_endpoint(Some(&endpoint))?;
        self.invalidate_drafts();
        self.policy.configure_endpoint(guard, transport);
        self.draft.set_model(endpoint.model.clone());
        self.config.llm_endpoint = Some(endpoint.origin.clone());
        self.stored_endpoint = Some(endpoint);
        Ok(self.snapshot())
    }

    pub(super) fn restore_endpoint(&mut self) {
        if let Some(endpoint) = &self.stored_endpoint {
            match endpoint.transport() {
                Ok((guard, transport)) => {
                    self.policy.configure_endpoint(guard, transport);
                    self.draft.set_model(endpoint.model.clone());
                    self.config.llm_endpoint = Some(endpoint.origin.clone());
                }
                Err(error) => self.config_problem = Some(error.explanation),
            }
        }
    }

    pub(super) fn persist_endpoint(
        &mut self,
        endpoint: Option<&StoredEndpoint>,
    ) -> Result<(), SessionRefusal> {
        let stored = StoredConfig {
            wizard_completed: self.wizard_completed,
            authorized_roots: self.config.authorized_roots.clone(),
            endpoint: endpoint.cloned(),
        };
        super::write_stored_config(&self.directory, &stored).map_err(
            |error: ConfigFileError| {
                self.config_problem = Some(error.to_string());
                refused("端点设置未能保存，当前设置没有更改。请检查配置目录是否可写后重试。")
            },
        )?;
        self.config_problem = None;
        Ok(())
    }

    pub(super) fn endpoint_snapshot(&self, snapshot: &mut ConfigSnapshot) {
        if let Some(endpoint) = &self.stored_endpoint {
            snapshot.llm_endpoint = Some(endpoint.snapshot());
            snapshot.llm_endpoint_notice = LLM_ENDPOINT_SAVED_NOTICE.to_owned();
        }
    }
}
