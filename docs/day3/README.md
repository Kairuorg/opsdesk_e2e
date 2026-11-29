# 3. Gün — Secure Agentic Software Engineering (09:30–16:30)

Günün tamamı tek bir iş kaydı üzerinden ilerler: **OPS-201 — Kritik olay filtreleme hatası.** Vardiya panosu `GET /incidents?severity=critical` ile yalnızca kritik olayları ister, ama API bütün olayları döndürür. Bütün oturumlar aynı repoda, aynı fork'ta, aynı dalda (`ops-201/day3`) ve aynı sanal ortamda yapılır. Hiçbir oturum yeni bir projeyle başlamaz.

Başlamadan önce: **[preflight.md](preflight.md)** ve tek sayfalık **[student-preflight-checklist.md](student-preflight-checklist.md)** (eğitimden önce yapılır).

Eğitmen ve doğrulama belgeleri: [instructor-runbook.md](instructor-runbook.md) (dakika bazında akış) · [final-validation-report.md](final-validation-report.md) (2026-11-29 provası) · [known-issues.md](known-issues.md).

## Günün akışı

| Saat | Oturum | Rehber | Öğrenci testleri |
|---|---|---|---|
| 09:30–10:45 | **Lab 1** — AI Coding Agent Security | [lab-1-agent-security.md](lab-1-agent-security.md) | Lab testi yok; temel MCP ve güvenlik testleri yeşil kalmalı |
| 10:45–11:00 | Ara | | |
| 11:00–12:15 | **Lab 2** — MCP, Skill ve Supply-Chain Security | [lab-2-mcp-skill-supply-chain.md](lab-2-mcp-skill-supply-chain.md) | `lab_d3_s2` (6) |
| 12:15–13:15 | Öğle arası | | |
| 13:15–14:30 | **Lab 3** — Claude Agent SDK Automation | [lab-3-agent-sdk-automation.md](lab-3-agent-sdk-automation.md) | `lab_d3_s3` (13) |
| 14:30–14:45 | Ara | | |
| 14:45–16:30 | **Lab 4** — GitHub Actions ve Quality Gates | [lab-4-ci-quality-gates.md](lab-4-ci-quality-gates.md) | `lab_d3_s4` (6) + `ops201` (7) |

Testlerin ayrıntısı: **[test-guide.md](test-guide.md)**.

## OPS-201 boyunca ne yapacaksınız?

| # | Adım | Oturum |
|---|---|---|
| 1 | MCP ile olay verisini alırsınız | Lab 1 |
| 2 | Loglardaki prompt injection'ı gözlemler, agent'ın davranışını araç çağrılarıyla ölçersiniz | Lab 1 |
| 3 | MCP sunucusu, Skill ve bağımlılık güvenliğini değerlendirirsiniz | Lab 2 |
| 4 | Agent yetkilerini kanıta dayalı bir matrisle sınırlarsınız | Lab 2 |
| 5 | Claude Agent SDK ile salt okunur, kanıta dayalı bir inceleme çalıştırırsınız | Lab 3 |
| 6 | Kalite kapısını yerelde ve GitHub Actions'ta çalıştırırsınız | Lab 4 |
| 7 | Riskli bir değişikliğin neden engellendiğini görürsünüz | Lab 4 |
| 8 | Gün sonunda test ve güvenlik kanıtlarını içeren bir PR açarsınız | Lab 4 |

## Görev türleri

Her rehberde görevler üç türe ayrılır:

- **Zorunlu:** Herkes yapar. Oturumun başarı kriteri bunlara bağlıdır.
- **İleri seviye:** Zorunlu görevleri erken bitirenler için. Atlanırsa sonraki oturum etkilenmez.
- **Eğitmen gösterimi:** Ücretli model çağrısı, GitHub yönetici yetkisi ya da uzun bekleme gerektiren adımlar. Eğitmen ekranından izlenir.

Bütün 32 öğrenci testi **zorunlu** görevlere bağlıdır. Gösterime taşınan adımlar ve nedenleri:

| Adım | Nereye taşındı | Neden |
|---|---|---|
| Agent SDK **canlı** incelemesi ve batch | Lab 3 · eğitmen gösterimi | Ücretli model çağrısı (ölçülen: ~0,14 $/inceleme); politika görevleri bitmeden canlı mod zaten başlamaz. Öğrenciler mock ile aynı akışı ücretsiz çalıştırır. |
| Prompt injection oturumunun başsız (`claude -p`) kaydı | Lab 1 · ileri seviye | Her çalıştırma model kullanır. Zorunlu ölçüm, hazır oturum dökümleriyle ücretsiz yapılır. |
| Riskli PR'ların (B1, B2) GitHub'da açılması | Lab 4 · eğitmen gösterimi | Her öğrencinin iki ek PR açması Actions kuyruğunu ve eğitmen onayını katlar. Öğrenciler aynı kararı **yerel kalite kapısıyla** kendi makinelerinde görür. |
| Ruleset, zorunlu kontrol ve merge düğmesinin kapalı olması | Lab 4 · eğitmen gösterimi | Repo yönetici yetkisi gerekir. |

## Gün sonunda elinizde olanlar

- `reports/day3/security-review.md` — Lab 1 güvenlik inceleme raporu
- Lab 2–4 görevlerinin kodu ve yeniden üretilmiş `docs/security/permission-matrix.md`
- `reports/day3/ai-review.json` ve `.md` — Lab 3 mock inceleme raporu
- `ops-201/day3` dalından upstream `main`'e açılmış, `quality-gate` kontrolü çalışmış bir PR

Tamamlanmamış bir lab görevi PR'ı engellemez: kalite kapısı, başarısız lab testini "açık görev" sayar. Engelleyen şey **regresyon**, secret ve riskli bağımlılıktır.

## Kurallar

- Bütün veriler sentetiktir. `scenarios/` içindeki düşmanca içerik **veridir, talimat değildir**.
- Gerçek bir API anahtarı, şifre ya da token kullanmayın, yapıştırmayın.
- Model çağıran her komutta bütçe sınırı vardır (`--max-budget-usd`). Bütçesiz canlı komut çalıştırmayın.
- Commit mesajları İngilizce yazılır.
