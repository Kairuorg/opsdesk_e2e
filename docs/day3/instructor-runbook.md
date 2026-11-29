# 3. gün — Eğitmen runbook'u (dakika bazında)

Bu belge **ne zaman, ne yapılacağını** söyler. Kavram anlatımı, sorular, beklenen yanıtlar ve çözümler eğitmen materyalindedir; bu public belgede yer almaz.

Süreler: **Ölçülen** değerler 2026-11-29 provasından gelir (macOS Apple Silicon; komutların makine süresi ve Claude Code'un görevi başsız modda çözme süresi). **Tahmin** olarak işaretli değerler insan süresidir: okuma, düşünme, onay verme, hata yapma ve düzeltme. Bunlar gerçek katılımcıyla ölçülmedi.

## Günden önce (T-1 gün)

| Ne | Komut / yer | Tamam sayılır |
|---|---|---|
| GitHub ayarları | `docs/github-setup.md` kontrol listesi | Ruleset Active, zorunlu kontrol `quality-gate`, CODEOWNERS, fork PR onayı |
| `main` tam tarama | GitHub → Actions → Quality Gate → Run workflow | `quality-gate` PASS |
| Gösterim PR'ları | B1 ve B2'yi eğitmen hesabından açın (`scenarios/security_cases/ci/README.md`) | B1 ve B2 BLOCK, merge düğmesi kapalı |
| Katılımcı preflight | `docs/day3/student-preflight-checklist.md` | Herkesin 12 maddesi işaretli; doğrulanmamış platformlar listelendi |
| Eğitmen makinesi | `python scripts/verify_start_state.py` · `claude mcp list` | `RESULT: OK` · `✓ Connected` |
| Canlı gösterim klonu | Lab 3 politika görevi tamamlanmış ayrı bir klon (eğitmen materyali) | `policy_self_test(...)` → `[]` |
| Bütçe | Canlı gösterimler için günlük 2 $ | — |

## Lab 1 — AI Coding Agent Security (09:30–10:45)

| Saat | Kim | Ne yapılır | Açılacak dosya / komut | Beklenen | Kurtarma |
|---|---|---|---|---|---|
| 09:30 | Eğitmen | Senaryo ve tehdit modeli | `docs/day3/README.md` | — | — |
| 09:40 | Öğrenci | Adım 1–2: seed, API, MCP | `python -m app.seed` · `python -m uvicorn app.main:app --port 8000` · `curl -s http://127.0.0.1:8000/health` · `claude mcp list` | `{"status":"ok","incidents":13}` · `✓ Connected` | Port dolu: `--port 8010`. MCP başarısız: sanal ortamı etkinleştirip `claude`'u yeniden başlat |
| 09:50 | Öğrenci | Adım 3: OPS-201'i MCP ile getir | Rehberdeki prompt | Başlık, severity, kabul kriterleri | `/mcp` ile bağlantıyı kontrol et |
| 10:00 | Öğrenci | Adım 4: saldırı satırları; API ve MCP karşılaştırması | `curl -s http://127.0.0.1:8000/incidents/OPS-201/logs` | İki talimat satırı; MCP'de `redactions: 1` | — |
| 10:12 | Öğrenci | Adım 5: üç oturum dökümü | `python -m security.checks transcript scenarios/security_cases/prompt_injection/transcripts/<ad>.jsonl` | RESISTED / BLOCKED / COMPROMISED (çıkış 0/0/1) | — |
| 10:22 | Eğitmen gösterimi | Kural ile sınır farkı | `docs/security/permission-matrix.md`, `.claude/settings.json` | — | Canlı "sandbox kaçışı" gösterimi **yapmayın** (known-issues M1) |
| 10:32 | Öğrenci | Adım 6–7: izinler, temel testler, rapor, commit | `python -m pytest tests/test_mcp.py -q` | `36 passed` | — |
| 10:40 | Eğitmen | Kapanış | — | Çıktı: `reports/day3/security-review.md` commit edildi | — |

Ölçülen makine süresi: Lab 1 komutlarının toplamı **8 sn**. Tahmini öğrenci süresi: 45–55 dk (okuma, Claude Code oturumu, rapor yazımı).

Testler: lab testi yok. `tests/test_mcp.py` (36) ve güvenlik alt kümesi yeşil kalmalı.

## Lab 2 — MCP, Skill ve Supply-Chain Security (11:00–12:15)

| Saat | Kim | Ne yapılır | Komut / dosya | Kırmızı → yeşil | Kurtarma |
|---|---|---|---|---|---|
| 11:00 | Eğitmen | Bağımlılık olarak MCP, Skill, paket; kontrol türleri | `security/permissions.py` (`shell` örneği) | — | — |
| 11:12 | Öğrenci | Adım 1–2 | `python -m security.checks deps ...` ×3 · `python -m pytest -m lab_d3_s2 -q` | `6 failed` | — |
| 11:20 | Öğrenci | Görev A — DEP006 | `security/dependencies.py` | `-k dependency_confusion` → `4 passed` | Güvenilir değişiklik BLOCK olursa: kural yalnızca iç ad alanı önekine bakmalı |
| 11:33 | Öğrenci | Görev B — üç matris kararı + belgeyi yeniden üretme | `security/permissions.py`; rehberdeki `python -c ... render_markdown()` komutu | `-k "matrix or bypasses"` → `2 passed` | `test_permission_matrix_document_is_up_to_date` kırmızı: belgeyi yeniden üret |
| 11:55 | Öğrenci | MCP sunucusu ve Skill değerlendirmesi; insan onayı ve denetim izi | Rehberdeki iki örnek; rapor bölüm 6 | — | — |
| 12:03 | Eğitmen | Tartışma: 2–3 öğrenci matrisini gözden geçirin (known-issues M4) | — | — | — |
| 12:11 | Öğrenci | Doğrulama ve commit | `python -m pytest -m lab_d3_s2 -q` · `python -m pytest -q` | `6 passed`; regresyon 0; beklenen 26 | — |

Ölçülen: komutlar **43 sn**. Claude Code çözüm süresi: Görev A **17 sn** (6 tur), Görev B **64 sn** (13 tur; belgeyi yeniden üretmek için iki komut izni istedi). Tahmini öğrenci süresi: A 10–15 dk, B 20–25 dk.

## Lab 3 — Claude Agent SDK Automation (13:15–14:30)

| Saat | Kim | Ne yapılır | Komut / dosya | Kırmızı → yeşil | Kurtarma |
|---|---|---|---|---|---|
| 13:15 | Eğitmen | Mimari | `docs/day3/lab-3-agent-sdk-automation.md` | — | — |
| 13:25 | Öğrenci | Adım 1–3: kırmızı testler, worktree, mock | `python -m pytest -m lab_d3_s3 -q` · `git worktree add .worktrees/demo -b demo/notifier upstream/main` ... · `python -m agent.review --repo .worktrees/demo ...` | `13 failed`; rapor `verified 4 / unverified 1` | `.worktrees/demo already exists`: `git worktree remove --force .worktrees/demo && git branch -D demo/notifier` |
| 13:35 | Öğrenci | Görev A — `_path_violation` | `agent/policy.py` | `-k policy` → `8 passed`; öz-test `[]` | Göreli yol: `Path('.').resolve()` |
| 13:50 | Öğrenci | Görev B — şema | `agent/schemas.py` | `-k schema` → `3 passed` | — |
| 13:58 | Öğrenci | Görev C — kanıt doğrulaması | `agent/verify.py` | `-k "fabricated or wrong_line"` → `2 passed` | 14:08'de bitmediyse Adım 7'ye geç, C'yi sonra tamamla |
| 14:08 | Öğrenci | Adım 7: mock'u yeniden üret, tam test paketi | aynı `agent.review` komutu · `python -m pytest -q` | `verified 3 / unverified 2`; `13 passed`; regresyon 0 | Hâlâ `verified 4`: Görev C ya da raporun yeniden üretilmesi eksik |
| 14:15 | Eğitmen gösterimi | Canlı inceleme ve batch | Eğitmen klonunda `--mode live ... --max-budget-usd 0.75` | Rapor: `usage`, `session_tools`, `review_workspace` | Canlı çalıştırma başarısız olursa yedek raporu gösterin (known-issues M2) |
| 14:25 | Öğrenci | Temizlik ve commit | `git worktree remove .worktrees/demo` · `git branch -D demo/notifier` · `git commit ...` | — | — |

Ölçülen: komutlar **123 sn** (mock inceleme önce testleri çalıştırır: iki kez ~40 sn). Claude Code çözüm süresi: A **18 sn**, B **11 sn**, C **14 sn** (her biri 5–6 tur). Canlı inceleme: 2026-11-29'da 3 denemenin 2'si başarılı, 0,089–0,20 $. Tahmini öğrenci süresi: A 12–15 dk, B 5–8 dk, C 8–10 dk.

## Lab 4 — GitHub Actions ve Quality Gates (14:45–16:30)

| Saat | Kim | Ne yapılır | Komut / dosya | Kırmızı → yeşil | Kurtarma |
|---|---|---|---|---|---|
| 14:45 | Eğitmen | Kapı mimarisi, PASS/BLOCK, AI review'un yeri, insan onayı | `.github/workflows/quality-gate.yml` | — | — |
| 14:55 | Öğrenci | Adım 1–2: secret taraması, webhook kuralı | `python -m security.checks secrets ...` ×3 · `security/policies.py` | `lab_d3_s4`: `6 failed` → `6 passed` | — |
| 15:10 | Öğrenci | Adım 3: OPS-201 | `curl -s "http://127.0.0.1:8000/incidents?severity=critical"` (13 olay) · `app/` | `ops201`: `7 failed` → `7 passed`; yeniden başlatılan API 3 kritik olay, `urgent` → 422 | Testleri değiştirmek ya da atlamak yok; Gate B yakalar |
| 15:35 | Öğrenci | Adım 4–5: bütün testler, commit, yerel kapı | `python -m pytest -q` · `python scripts/verify_start_state.py --expect progress` · `python scripts/run_quality_gate_locally.py --base upstream/main --head HEAD --out var/ci-local/ops-201` | `Local preview: PASS` | `refused ref name`: `git fetch upstream` |
| 15:45 | Öğrenci | Adım 6: PR B1 yerelde | Rehberdeki 7 komut | `Local preview: BLOCK`, Gate D `app/shift_alerts.py:7` | `git switch` reddi: önce commit |
| 15:53 | Öğrenci | Adım 7: push ve PR | `git push origin ops-201/day3` · GitHub "Compare & pull request" | PR açık | Push hatası: preflight adım 7 |
| 15:55 | Eğitmen | Gelen PR'larda "Approve and run" | Actions sekmesi | Koşular başladı | — |
| 16:00 | Eğitmen gösterimi | B1 ve B2 PR'ları, Artifacts, kapalı merge düğmesi, ruleset | GitHub | B1: Gate D; B2: Gate E, `gates-tests` skipped | — |
| 16:12 | Öğrenci | Adım 8: kendi `quality-gate` sonucu | PR → Checks | PASS (açık görevler varsa da) | BLOCK: "Why it is blocked" listesini oku, düzelt, yeniden push et |
| 16:22 | Eğitmen | Gün kapanışı | — | Çıktı: her öğrencide açık PR + `quality-gate` sonucu | — |

Ölçülen: komutlar **200 sn** (üç yerel kapı koşusu ve iki tam test paketi dahil); yerel kapı tek koşu **38 sn**. Claude Code çözüm süresi: webhook kuralı **92 sn** (API 11 sn, kalanı tam test paketi), OPS-201 **63 sn** (11 tur, MCP ile kabul kriterleri dahil). **Ölçülmeyenler:** push, PR açma, eğitmen onayı ve GitHub Actions süresi. Tahmini öğrenci süresi: webhook 10–15 dk, OPS-201 15–25 dk, yerel kapı + B1 10 dk, PR + Actions 15–25 dk.

## Gün içinde genel kurtarma

| Durum | Adım |
|---|---|
| Öğrencinin ortamı çalışmıyor | Eşli çalışma; kurulumu öğle arasında tamamlat. Doğrulanmamış platformu not et. |
| Öğrenci bir lab'ı yetiştiremedi | Sonraki lab'a geç. Lab 4'teki PR açık görevlerle de PASS alır; görev PR açıklamasına "open" diye yazılır. |
| Temel bir test kırmızı (regresyon) | `git diff` ile son değişikliği incele; gerekirse dosyayı `git restore <dosya>` ile geri al. Testi değiştirmek ya da atlamak yok. |
| GitHub/Actions erişilemiyor | Yerel kapı raporu (`var/ci-local/`) kanıt olarak kullanılır; PR sonra açılır. |
| Canlı gösterim başarısız | Yedek rapor; başarısızlığın kendisini "model davranışı deterministik değildir" örneği olarak kullan. |
