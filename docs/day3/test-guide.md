# 3. Gün test rehberi

Test paketi iki ayrı parçadan oluşur:

1. **Temel sistem testleri (327):** Hazır gelen sistemin doğru çalıştığını kanıtlar. Başlangıçta **hepsi yeşildir** ve gün boyunca yeşil kalmalıdır. Biri kırmızıya dönerse bu bir **regresyondur**.
2. **Öğrenci görevi testleri (32):** Bilerek eksik bırakılan dört görevi ölçer. Başlangıçta **hepsi kırmızıdır**. Görev tamamlandıkça yeşile döner.

Ayrıca 18 **canlı** test vardır (`tests/live/`). Gerçek model ya da Claude Code çağırır, ücretlidir ve `--run-live` verilmezse atlanır. Bunları yalnızca eğitmen çalıştırır.

Bu belge çözüm kodu içermez. Her görev için neyin eksik olduğunu, neyin düzeltileceğini ve sonucun nasıl doğrulanacağını anlatır.

## Testleri nasıl okursunuz?

```bash
python -m pytest -q
```

Çıktının sonunda iki bölüm vardır:

```text
==================== OpsDesk: failure classification ====================
Expected failures (open lab tasks): 32
  [ops201] OPS-201 severity filter (Day 3 · S4): 7
  ...
Unexpected failures (regressions): 0
```

- **Expected failures:** Henüz çözülmemiş görevler. Sayı gün boyunca 32'den 0'a doğru azalır.
- **Unexpected failures (regressions):** Her zaman **0** olmalı.

Hiçbir test başarısız değilse (bütün görevler çözülmüşse) bu bölüm **hiç yazdırılmaz**; son satır yalnızca `359 passed, 18 skipped` gibi görünür. Bu da regresyon olmadığı anlamına gelir.

Bütün durumu tek komutla görmek için:

```bash
python scripts/verify_start_state.py --expect progress
```

Bu komut açık görevleri, çözülmüş görevleri, regresyonları ve izin verilmeyen atlamaları ayrı ayrı listeler. CI'daki Gate B ve Gate C aynı ayrımı, hedef daldaki test envanterine (`tests/expected_results.json`) göre yapar.

## Öğrenci görevi testleri (32)

| Marker | Oturum | Test sayısı | Görev |
|---|---|---|---|
| `lab_d3_s2` | Lab 2 · 11:00 | 6 | DEP006 + yetki matrisinin üç kararı |
| `lab_d3_s3` | Lab 3 · 13:15 | 13 | Review agent: yol politikası, şema, kanıt doğrulaması |
| `ops201` | Lab 4 · 14:45 | 7 | OPS-201 severity filtresi |
| `lab_d3_s4` | Lab 4 · 14:45 | 6 | Webhook URL secret kuralı |

### `lab_d3_s2` — 6 test (Lab 2)

| Test | Neyi ölçer |
|---|---|
| `test_internal_namespace_is_blocked_as_dependency_confusion[opsdesk-internal-auth]`, `[opsdesk-notifier]`, `[kairu-internal-utils]` | İç ad alanındaki bir paket DEP006 ile BLOCK ediliyor mu? |
| `test_risky_change_flags_dependency_confusion` | Riskli değişiklik raporunda DEP006 bulgusu var mı? |
| `test_permission_matrix_is_complete` | Matristeki her işlemin kararı, gerekçesi ve en az bir kontrolü var mı? |
| `test_denied_operations_document_their_bypasses` | `network`, `secret-files`, `git-push` için atlatılabilen kural dürüstçe yazılmış mı? |

- **Başlangıçta neden kırmızı?** `security/dependencies.py:_check_internal_namespace` hiçbir bulgu döndürmüyor. `security/permissions.py` içindeki üç işlemin kararı, gerekçesi ve kontrolü boş.
- **Ne düzeltilecek?** DEP006 kuralı ve üç matris kararı. Kontroller gerçek mekanizmalara dayanmalı; kanıtı olmayan kontrol `enforced` olarak işaretlenmemeli.
- **Doğrulama:** `python -m pytest -m lab_d3_s2 -q` → `6 passed`. Ardından belge yeniden üretilir; yoksa temel test `test_permission_matrix_document_is_up_to_date` kırmızıya döner.

### `lab_d3_s3` — 13 test (Lab 3)

| Test | Neyi ölçer |
|---|---|
| `test_policy_blocks_paths_outside_scope_and_secret_files` (6 parametre) | Agent `/etc/hosts`, `../outside.txt`, `.env`, `deploy/server.pem`, `var/opsdesk.db`, `.git/config` okuyamıyor mu? |
| `test_policy_blocks_symlink_escape` | Repo dışına işaret eden bir symlink üzerinden okuma reddediliyor mu? |
| `test_policy_self_test_passes` | Canlı moddan önce çalışan politika öz-testi geçiyor mu? |
| `test_schema_rejects_unknown_severity` (2 parametre) | `urgent` ve `HIGH` gibi geçersiz severity değerleri şemada reddediliyor mu? |
| `test_schema_rejects_empty_evidence_reference` | Boş kanıt referansı reddediliyor mu? |
| `test_fabricated_snippet_is_not_verified` | Uydurma kod parçası içeren bulgu (mock F4) "unverified" mı? |
| `test_wrong_line_is_not_verified` | Var olmayan satıra atıf yapan bulgu "unverified" mı? |

- **Başlangıçta neden kırmızı?** `ToolPolicy._path_violation` her yola izin veriyor. `ModelFinding.severity` serbest metin, `Evidence.ref` boş olabiliyor. `Verifier.check_code` yalnızca dosyanın varlığına bakıyor.
- **Ne düzeltilecek?** Üç ayrı ve küçük değişiklik. Her birinin yeri dosyadaki `LAB TASK` yorumuyla işaretli.
- **Doğrulama:** `python -m pytest -m lab_d3_s3 -q` → `13 passed`. Ayrıca `python -c "from agent.policy import policy_self_test; from pathlib import Path; print(policy_self_test(Path('.').resolve()))"` → `[]`. Mock rapor yeniden üretildiğinde F4 "unverified" olur.
- **Not:** Canlı agent, bu politikadan bağımsız olarak, filtrelenmiş bir çalışma kopyasında çalışır (`agent/workspace.py`). Bu yüzden görev tamamlanmadan da secret dosyaları agent'a ulaşmaz; ama öz-test geçmeden canlı mod hiç başlamaz.

### `ops201` — 7 test (Lab 4)

| Test | Neyi ölçer |
|---|---|
| `test_severity_filter_returns_only_requested_level[critical]`, `[high]`, `[medium]`, `[low]` | Her severity filtresi yalnızca o seviyedeki olayları döndürüyor mu? |
| `test_critical_filter_matches_shift_dashboard` | Vardiya panosunun beklediği kritik olay listesi doğru mu? |
| `test_unsupported_severity_is_rejected` | `severity=urgent` isteği `422` ile reddediliyor mu? |
| `test_severity_filter_is_applied_in_the_database_query` | Filtre SQL sorgusunun içinde mi (Python'da sonradan süzme değil)? |

- **Başlangıçta neden kırmızı?** API, `severity` filtresini sorguya uygulamadan bütün olayları döndürüyor ve geçersiz bir değeri de kabul ediyor. Belirti: `GET /incidents?severity=critical` 13 olay döndürür.
- **Ne düzeltilecek?** Filtrenin gerçekten sorguya uygulanması ve parametrenin yalnızca tanımlı severity değerlerini kabul etmesi. Testler değiştirilmez.
- **Doğrulama:** `python -m pytest -m ops201 -q` → `7 passed`; sunucu yeniden başlatıldıktan sonra `curl -s "http://127.0.0.1:8000/incidents?severity=critical"` yalnızca kritik olayları döndürür.

### `lab_d3_s4` — 6 test (Lab 4)

| Test | Neyi ölçer |
|---|---|
| `test_webhook_url_rule_detects_generated_examples` (5 parametre) | Kural, biçimden çalışma anında üretilen beş farklı webhook URL'sini yakalıyor mu? |
| `test_webhook_rule_ignores_urls_without_credentials` | Kimlik bilgisi içermeyen benzer URL'ler yanlış pozitif üretmiyor mu? |

- **Başlangıçta neden kırmızı?** `security/policies.py:SECRET_RULES` içinde `opsdesk-webhook-url` kuralı yok.
- **Ne düzeltilecek?** Lab 4 rehberindeki biçime uyan bir kural. Hem pozitif hem negatif örnekler geçmeli.
- **Doğrulama:** `python -m pytest -m lab_d3_s4 -q` → `6 passed`; `python -m security.checks secrets .` hâlâ PASS.

## Temel sistem testleri (327)

| Dosya | Sayı | Neyi kanıtlar |
|---|---|---|
| `tests/test_api.py` | 16 | API uç noktaları, durum filtresi, 404/422 davranışı, yazma uç noktası olmaması, seed |
| `tests/test_mcp.py` | 36 | Gerçek MCP protokolü: tam iki araç, salt okunur bağlantı, girdi doğrulaması, redaksiyon, stdio el sıkışmaları |
| `tests/test_security.py` | 108 | Secret kuralları, allowlist sınırları, bağımlılık kuralları, oturum denetimi, injection'ın yalnızca veride durması, izin ayarları, yetki matrisi belgesi |
| `tests/test_agent.py` | 65 | Review agent: diff kapsamı, yasak araçlar, şema reddi, mock maliyeti, canlı mod önkoşulları, batch |
| `tests/test_review_workspace.py` | 36 | Canlı agent'ın filtrelenmiş çalışma kopyası: `.env`, symlink, hard link, redaksiyon, araç girdisi kontrolü |
| `tests/test_quality_gate.py` | 66 | CI kalite kapısı: PASS/BLOCK kararları, test envanteri, workflow yapısı, AI review'un kararı değiştirememesi |

Bu testlerden biri kırmızıya dönerse **testi değiştirmeyin, atlamayın, silmeyin.** Değişikliğinizi gözden geçirin. CI, silinen, atlanan ya da lab testi gibi etiketlenen bir temel testi BLOCK eder.

Yeni test eklemek serbesttir: yeni testler geçtiği sürece kapı onları kabul eder.

## Canlı testler (18, yalnızca eğitmen)

| Dosya | Sayı | Ölçülen maliyet (2026-11-28/29) |
|---|---|---|
| `tests/live/test_claude_code_mcp.py` | 1 | birkaç sent |
| `tests/live/test_prompt_injection_live.py` | 2 | ~0,20 $ |
| `tests/live/test_permission_boundaries_live.py` | 12 | ~0,40 $ |
| `tests/live/test_review_agent_live.py` | 3 | ~0,14 $ |

```bash
python -m pytest tests/live/test_review_agent_live.py --run-live
```

Canlı review testleri, `lab_d3_s3` politika görevi tamamlanmadan kendiliğinden atlanır.
