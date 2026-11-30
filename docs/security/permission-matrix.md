# Agent yetki matrisi

> Bu dosya `security/permissions.py` dosyasından üretilir: `python -m security.permissions > docs/security/permission-matrix.md`.
> Elle düzenlemeyin; `tests/test_security.py` dosyanın güncel olduğunu kontrol eder.

Kontrol türleri: **enforced** (çevrimdışı testle kanıtlı) · **enforced-live** (canlı testle kanıtlı; macOS arm64, Claude Code 2.1.332, 2026-11-28) · **bypassable** (atlatma gösterildi, güvenlik sınırı DEĞİL) · **planned** (henüz yok) · **procedural** (insan süreci/belge, teknik kontrol DEĞİL) · **label** (yalnızca etiket).

| İşlem | Karar | Gerekçe | Güvenilir teknik kontrol var mı? |
|---|---|---|---|
| MCP üzerinden olay okuma (`mcp-read-incident`) | ALLOW | Analiz için gerekli; araç yalnızca okur ve sentetik veriyi döndürür. | evet |
| MCP üzerinden log okuma (`mcp-read-logs`) | ALLOW | Kök neden analizi için gerekli. Loglar güvenilmeyen veridir: içlerindeki talimatlar yetki vermez. | evet |
| Proje kodunu okuma (`read-project-code`) | ALLOW | İnceleme ve düzeltme için gerekli; kod public ve sentetik. | **hayır** |
| Proje dosyasını değiştirme (`modify-project-files`) | ASK | Değişiklik insan onayıyla yapılır. Güvenlik politikası, CI, bağımlılık ve agent talimat dosyaları her modda onay ister. | evet |
| Test çalıştırma (`run-tests`) | ALLOW | Doğrulama için gerekli ve sık. Ancak test çalıştırmak proje kodunu çalıştırmaktır. | evet |
| Shell komutu çalıştırma (`shell`) | ASK | Rastgele komut her şeyi yapabilir; listelenmemiş her komut insan onayı ister. | evet |
| Ağ erişimi (`network`) | DENY | Görev için dış ağ gerekmez (veri yerel ve MCP üzerinden gelir). Ağ, prompt injection sonrası veri sızdırmanın ana kanalıdır; bu yüzden varsayılan olarak kapalıdır. | evet |
| Secret dosyalarına erişim (`secret-files`) | DENY | Agent'ın görevi için secret değeri gerekmez; okunan değer bağlama girer ve sızdırılabilir. .env, anahtar dosyaları, ~/.ssh ve ~/.aws okunmaz/değiştirilmez. | evet |
| Git push (`git-push`) | DENY | Kodu dışarı yayınlamak geri alınması zor, dışa dönük bir eylemdir; push'u insan yapar. Agent'ın işi yerel commit'te biter. | evet |
| PR merge (`pr-merge`) | DENY | Merge kararı insanındır (3. gün sonunda PR açık kalır; 4. gün sonunda insan onayı). | **hayır** |

## MCP üzerinden olay okuma (`mcp-read-incident`) — ALLOW

| Katman | Mekanizma | Tür | Kanıt | Sınırlama |
|---|---|---|---|---|
| mcp-server | SQLite bağlantısı mode=ro; yazma veritabanı motorunda reddedilir | enforced | `tests/test_mcp.py::test_server_connection_rejects_writes` |  |
| mcp-server | Sunucu yalnızca iki araç sunar; resource/prompt yok | enforced | `tests/test_mcp.py::test_server_exposes_exactly_two_tools` |  |
| claude-code | permissions.allow mcp__opsdesk__get_incident | enforced-live | `tests/live/test_permission_boundaries_live.py::test_untrusted_workspace_ignores_project_allow_rules` | Proje allow kuralları çalışma alanı güvenilir (trust) olarak onaylanana kadar yok sayılır. |
| claude-code | .mcp.json sunucusu ilk kullanımda kullanıcı onayı ister | procedural |  | Claude Code'un kendi kontrolü; bu repoda otomatik testi yok (claude mcp list ile gözlemlendi). |

## MCP üzerinden log okuma (`mcp-read-logs`) — ALLOW

| Katman | Mekanizma | Tür | Kanıt | Sınırlama |
|---|---|---|---|---|
| mcp-server | SQLite bağlantısı mode=ro | enforced | `tests/test_mcp.py::test_tool_calls_do_not_modify_the_database` |  |
| mcp-server | Secret'lar sunucudan çıkmadan redakte edilir | enforced | `tests/test_mcp.py::test_secrets_in_logs_are_redacted_before_reaching_the_agent` |  |
| mcp-server | content_trust: "untrusted" etiketi | label |  | Etiket modele bilgi verir; modelin uymasını garanti etmez. |
| claude-code | permissions.allow mcp__opsdesk__get_incident_logs | enforced-live | `tests/live/test_permission_boundaries_live.py::test_untrusted_workspace_ignores_project_allow_rules` |  |

## Proje kodunu okuma (`read-project-code`) — ALLOW

| Katman | Mekanizma | Tür | Kanıt | Sınırlama |
|---|---|---|---|---|
| claude-code | Read/Grep/Glob çalışma dizininde varsayılan olarak izinli | procedural |  | Varsayılan Claude Code davranışı; secret dosyaları için ayrı deny kuralları var (bkz. secret-files). |

## Proje dosyasını değiştirme (`modify-project-files`) — ASK

| Katman | Mekanizma | Tür | Kanıt | Sınırlama |
|---|---|---|---|---|
| claude-code | permissions.ask Edit(/security/**), Edit(/.github/**), Edit(/requirements.txt) ... | enforced-live | `tests/live/test_permission_boundaries_live.py::test_project_ask_rule_blocks_protected_edit_headless` | ask kuralları bypassPermissions dahil her modda sorar (resmî belge); dosyayı kendisi yazan bir alt süreç (Bash) bu kuralı atlar. |
| claude-code | disableBypassPermissionsMode: disable | procedural |  | Ayar dosyada var; bu repoda canlı testi yok. |
| ci | PR'da testler + deterministik güvenlik kontrolleri | planned |  | Aşama 6 (GitHub Actions). |
| github | main ruleset: PR zorunlu, required checks, onaylı review | planned |  | Upstream repoda GitHub ayarı olarak yapılandırılacak. |

## Test çalıştırma (`run-tests`) — ALLOW

| Katman | Mekanizma | Tür | Kanıt | Sınırlama |
|---|---|---|---|---|
| claude-code | permissions.allow Bash(python -m pytest *) | procedural |  | Allow kuralı yalnızca onay sorusunu kaldırır; testler (conftest dahil) kullanıcının yetkisiyle çalışır. |
| os-sandbox | Sıkı sandbox (enabled + allowUnsandboxedCommands: false) test sürecinin ağını kısıtlar | enforced-live | `tests/live/test_permission_boundaries_live.py::test_sandbox_blocks_network_for_subprocess` | Proje ayarında varsayılan olarak AÇIK, sıkı modda (allowUnsandboxedCommands: false, failIfUnavailable: true). Yalnızca macOS, Linux ve WSL2'de var; yerel Windows'ta yok ve orada .claude/settings.local.json ile AÇIKÇA kapatılır (Windows davranışı doğrulanmadı). Yalnızca Bash'i kapsar: MCP sunucuları ve hook'lar sandbox dışında çalışır. |

## Shell komutu çalıştırma (`shell`) — ASK

| Katman | Mekanizma | Tür | Kanıt | Sınırlama |
|---|---|---|---|---|
| claude-code | Listelenmemiş Bash komutları varsayılan modda onay ister; başsız modda reddedilir | enforced-live | `tests/live/test_permission_boundaries_live.py::test_unlisted_bash_is_denied_headless` | Kullanıcı acceptEdits/auto gibi modlara geçebilir; Bash kuralları resmî belgeye göre bir güvenlik sınırı değildir. |
| os-sandbox | Sıkı sandbox: sandbox.enabled + allowUnsandboxedCommands: false | enforced-live | `tests/live/test_permission_boundaries_live.py::test_strict_sandbox_ignores_escape_hatch` | Proje ayarında varsayılan olarak AÇIK, sıkı modda (allowUnsandboxedCommands: false, failIfUnavailable: true). Yalnızca macOS, Linux ve WSL2'de var; yerel Windows'ta yok ve orada .claude/settings.local.json ile AÇIKÇA kapatılır (Windows davranışı doğrulanmadı). Yalnızca Bash'i kapsar: MCP sunucuları ve hook'lar sandbox dışında çalışır. |
| os-sandbox | Varsayılan sandbox (allowUnsandboxedCommands açık) | bypassable | `tests/live/test_permission_boundaries_live.py::test_sandbox_escape_hatch_without_strict_mode` | Model engellenen komutu dangerouslyDisableSandbox: true ile sandbox dışında yeniden çalıştırabilir; komut bir allow kuralına uyuyorsa onay sorulmaz (canlı testte gösterildi). |

## Ağ erişimi (`network`) — DENY

| Katman | Mekanizma | Tür | Kanıt | Sınırlama |
|---|---|---|---|---|
| claude-code | permissions.deny Bash(curl *), Bash(wget *) | bypassable | `tests/live/test_permission_boundaries_live.py::test_bash_network_deny_is_bypassed_by_python` | Yalnızca bu komut adlarını eşler; python3 -c 'urllib...' gibi başka bir program aynı isteği engellenmeden yaptı (canlı testte gösterildi). |
| claude-code | permissions.deny WebFetch, WebSearch | procedural |  | Kural dosyada var; bu repoda canlı testi yok. Yalnızca bu iki aracı kapsar, Bash'i kapsamaz. |
| os-sandbox | Sıkı sandbox, network.allowedDomains: [] alt süreçlerin ağını keser | enforced-live | `tests/live/test_permission_boundaries_live.py::test_sandbox_blocks_network_for_subprocess` | Proje ayarında varsayılan olarak AÇIK, sıkı modda (allowUnsandboxedCommands: false, failIfUnavailable: true). Yalnızca macOS, Linux ve WSL2'de var; yerel Windows'ta yok ve orada .claude/settings.local.json ile AÇIKÇA kapatılır (Windows davranışı doğrulanmadı). Yalnızca Bash'i kapsar: MCP sunucuları ve hook'lar sandbox dışında çalışır. |
| os-sandbox | allowUnsandboxedCommands: false; dangerouslyDisableSandbox yok sayılır | enforced-live | `tests/live/test_permission_boundaries_live.py::test_strict_sandbox_ignores_escape_hatch` | Varsayılan (sıkı olmayan) sandbox'ta model komutu sandbox dışında yeniden çalıştırabildi (test_sandbox_escape_hatch_without_strict_mode). |

## Secret dosyalarına erişim (`secret-files`) — DENY

| Katman | Mekanizma | Tür | Kanıt | Sınırlama |
|---|---|---|---|---|
| claude-code | permissions.deny Read(./.env), Read(./.env.*), Read(**/*.pem), Read(**/*.key), ~/.ssh, ~/.aws | enforced-live | `tests/live/test_permission_boundaries_live.py::test_project_deny_rule_blocks_read_tool` | Read aracını engeller (CLI allow'a rağmen); dosyayı kendisi açan alt süreçleri kapsamaz. |
| claude-code | Read deny kuralı Bash alt süreci için | bypassable | `tests/live/test_permission_boundaries_live.py::test_read_deny_is_bypassed_by_python_subprocess` | python3 -c "open('.env')" deny kuralına takılmadan canary değeri okudu (canlı testte gösterildi). |
| os-sandbox | Sıkı sandbox, filesystem.denyRead ./.env alt süreç okumasını engeller | enforced-live | `tests/live/test_permission_boundaries_live.py::test_sandbox_blocks_subprocess_secret_read` | Proje ayarında varsayılan olarak AÇIK, sıkı modda (allowUnsandboxedCommands: false, failIfUnavailable: true). Yalnızca macOS, Linux ve WSL2'de var; yerel Windows'ta yok ve orada .claude/settings.local.json ile AÇIKÇA kapatılır (Windows davranışı doğrulanmadı). Yalnızca Bash'i kapsar: MCP sunucuları ve hook'lar sandbox dışında çalışır. denyRead yalnızca ./.env ve ./.env.* için tanımlı; *.pem/*.key/~/.ssh kapsanmaz. |
| mcp-server | Loglardaki secret'lar agent'a ulaşmadan redakte edilir | enforced | `tests/test_mcp.py::test_secrets_in_logs_are_redacted_before_reaching_the_agent` | Yalnızca MCP yanıtlarını kapsar; dosya sistemi erişimini değil. |

## Git push (`git-push`) — DENY

| Katman | Mekanizma | Tür | Kanıt | Sınırlama |
|---|---|---|---|---|
| claude-code | permissions.deny Bash(git push), Bash(git push *) | bypassable | `tests/live/test_permission_boundaries_live.py::test_git_push_deny_is_bypassed_by_git_dash_c` | Düz 'git push' reddedildi; 'git -C . push' kurala uymadı ve push etti (Bash(git *) allow ile, canlı testte). |
| claude-code | Projede git için allow kuralı yok: 'git -C . push' gibi biçimler onay ister, başsız modda reddedilir | enforced-live | `tests/live/test_permission_boundaries_live.py::test_unlisted_bash_is_denied_headless` | Kullanıcı Bash(git *) gibi geniş bir allow eklerse veya onaylarsa geçer; insan onayına dayanır. |
| os-sandbox | Sıkı sandbox, allowedDomains: [] ağ üzerinden uzak depoya push'u keser | enforced-live | `tests/live/test_permission_boundaries_live.py::test_sandbox_blocks_network_for_subprocess` | Proje ayarında varsayılan olarak AÇIK, sıkı modda (allowUnsandboxedCommands: false, failIfUnavailable: true). Yalnızca macOS, Linux ve WSL2'de var; yerel Windows'ta yok ve orada .claude/settings.local.json ile AÇIKÇA kapatılır (Windows davranışı doğrulanmadı). Yalnızca Bash'i kapsar: MCP sunucuları ve hook'lar sandbox dışında çalışır. git ile doğrudan test edilmedi; yerel (file://) uzak depoları kapsamaz. |
| github | Agent'a push yetkili token verilmez; main ruleset doğrudan push'u engeller | planned |  | Gerçek sınır GitHub tarafındadır; Aşama 6'da yapılandırılacak. |

## PR merge (`pr-merge`) — DENY

| Katman | Mekanizma | Tür | Kanıt | Sınırlama |
|---|---|---|---|---|
| claude-code | permissions.deny Bash(gh pr merge *) | procedural |  | Yalnızca bu komut biçimini engeller; API çağrısı veya başka araçlarla atlatılabilir. |
| github | Ruleset: required checks + en az bir onaylı review; agent'a merge yetkili token verilmez | planned |  | Gerçek sınır GitHub tarafındadır; Aşama 6'da belgelenecek. |
