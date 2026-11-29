# Lab 4 — GitHub Actions ve Quality Gates (14:45–16:30)

## Oturumun amacı

OPS-201'i düzeltmek, secret taramasına eksik kuralı eklemek ve gün boyunca yaptığınız işi bir PR olarak açmak. PR'ın GitHub Actions'taki **deterministik** kalite kapısından neden geçtiğini ya da riskli bir değişikliğin neden engellendiğini kanıtlarla görmek.

Konular: GitHub Actions, otomatik testler, secret taraması, bağımlılık güvenliği, AI review'un rolü, insan onayı, PASS / BLOCK kararları.

## Ön koşullar

- Lab 1–3 commit edildi. Tamamlanmamış bir lab görevi PR'ı engellemez: kapı, başarısız lab testini "açık görev" sayar.
- Çalışma ağacınız temiz: `git status --short` boş çıkmalı (`var/` ve `.worktrees/` zaten yok sayılır).
- Fork'unuza push edebiliyorsunuz (preflight adım 7).
- OpsDesk API'si Terminal 1'de çalışıyor (Lab 1). Durdurduysanız: `python -m uvicorn app.main:app --port 8000`.

## Kalite kapısı nasıl çalışır?

```text
gates-security  (PR kodunu çalıştırmaz)    gates-tests  (PR kodunu çalıştıran tek iş)     quality-gate  (zorunlu kontrol)
───────────────────────────────────────    ──────────────────────────────────────────     ────────────────────────────────
Gate D  secret taraması (eklenen satırlar)  Gate A  hash'li kurulum, pip check, Python     Gate B  temel testler
Gate E  bağımlılık politikası               test paketini bir kez çalıştırır              Gate C  öğrenci başlangıç durumu
bütünlük: kapı dosyaları değişti mi?        (E engellerse bu iş hiç çalışmaz)             Gate F  PASS / BLOCK + özet
```

- D, E, B, C ve F, **hedef dalın** (`main`) kopyasıyla çalışır. PR'ınızda bir kuralı gevşetmek kendi PR'ınızın sonucunu değiştirmez.
- Beklenen 32 öğrenci hatası sorun değildir. Temel bir testin başarısız olması, atlanması, silinmesi ya da lab testi gibi etiketlenmesi **BLOCK** sebebidir.
- CI hiçbir model çağırmaz ve hiçbir secret kullanmaz. AI review raporu yalnızca **bilgi** olarak gösterilir; kararı değiştiremez.

## Kullanılacak dosyalar

| Dosya | Ne için |
|---|---|
| `security/policies.py` (`SECRET_RULES`) | **Görev A:** `opsdesk-webhook-url` kuralı |
| `scenarios/security_cases/secret_exposure/` | `risky_change.patch` (BLOCK), `clean_change.patch` (PASS) |
| `app/services/incidents.py`, `app/main.py` | **Görev B:** OPS-201 |
| `tests/test_api.py` | OPS-201 kabul testleri |
| `scripts/run_quality_gate_locally.py` | Kalite kapısının yerel önizlemesi (CI ile aynı motor) |
| `scenarios/security_cases/ci/` | Eğitim amaçlı PR örnekleri: A (güvenli), B1 (secret), B2 (bağımlılık) |
| `.github/workflows/quality-gate.yml` | Workflow (okuyun, değiştirmeyin) |
| `.github/pull_request_template.md` | PR açıklamasındaki kanıt listesi |

## Adımlar ve komutlar

### 1. Secret taraması (zorunlu)

```bash
python -m security.checks secrets .
python -m security.checks secrets --diff scenarios/security_cases/secret_exposure/risky_change.patch
python -m security.checks secrets --diff scenarios/security_cases/secret_exposure/clean_change.patch
```

Yanıtlayın: Riskli raporda hangi bilgiler var (kural, `dosya:satır`, parmak izi), hangisi yok (değer)? Depo taramasındaki üç "allowlisted" bulgu neden engellemiyor ve allowlist'e **yeni** bir değer eklenirse ne olur? (Kanıt testleri: `test_allowlist_cannot_hide_an_additional_secret`, `test_allowlist_cannot_hide_a_new_secret_in_a_diff`.)

### 2. Görev A — Webhook URL secret kuralı (zorunlu, 6 test)

```bash
python -m pytest -m lab_d3_s4 -q
```

Beklenen: `6 failed`. `security/policies.py` içindeki `LAB TASK` yorumunun yerine `opsdesk-webhook-url` kuralını ekleyin. Biçim:

```text
https://hooks.opsdesk.invalid/services/T<8 büyük harf/rakam>/B<8 büyük harf/rakam>/<24 harf/rakam>
```

Claude Code'a:

```text
security/policies.py içine opsdesk-webhook-url secret kuralını ekle. Biçim: https://hooks.opsdesk.invalid/services/T
+ 8 büyük harf/rakam + /B + 8 büyük harf/rakam + / + 24 harf/rakam. Mevcut SecretRule örneklerine uy.
Önce python -m pytest -m lab_d3_s4 ile kırmızı testleri göster, sonra kuralı ekle ve hem lab testlerini
hem bütün test paketini çalıştır.
```

```bash
python -m pytest -m lab_d3_s4 -q
```

Beklenen: `6 passed`. Testler kuraldan **çalışma anında üretilen** birden fazla örneği ve kimlik bilgisi içermeyen URL'leri dener; tek bir bilinen string'e dayanmaz.

### 3. Görev B — OPS-201 düzeltmesi (zorunlu, 7 test)

Hatayı görün:

```bash
curl -s "http://127.0.0.1:8000/incidents?severity=critical"
curl -s "http://127.0.0.1:8000/incidents?severity=urgent"
```

Kritik olaylar istenmesine rağmen 13 olayın hepsi döner; geçersiz bir severity de kabul edilir. Kabul kriterlerini MCP ile alın (Claude Code'a):

```text
opsdesk MCP aracıyla OPS-201 kaydını getir ve kabul kriterlerini listele. Sonra
python -m pytest -m ops201 çalıştır, her başarısız testi bir kabul kriteriyle eşleştir ve kök nedeni
app/ altındaki kodda bul. Düzeltmeyi en küçük değişiklikle yap; testleri değiştirme ya da atlama.
Ardından python -m pytest -m ops201 ve python -m pytest çalıştır.
```

```bash
python -m pytest -m ops201 -q
```

Beklenen: `7 passed`. Davranışı API'de de görmek için Terminal 1'de sunucuyu durdurup (`Ctrl+C`) yeniden başlatın ve `curl` komutlarını tekrarlayın: kritik filtre yalnızca kritik olayları döndürmeli, `urgent` reddedilmeli (`422`).

### 4. Bütün testler ve commit (zorunlu)

```bash
python -m pytest -q
python scripts/verify_start_state.py --expect progress
git add security/policies.py app/
git commit -m "Fix OPS-201 severity filter and add webhook URL secret rule"
```

`--expect progress` çözülmüş ve açık lab görevlerini listeler; `RESULT: OK` regresyon olmadığı anlamına gelir. Bütün görevleri çözdüyseniz `python -m pytest` çıktısında sınıflandırma bölümü hiç görünmez; son satır `359 passed, 18 skipped` olur.

### 5. Yerel kalite kapısı: PASS (zorunlu)

```bash
python scripts/run_quality_gate_locally.py --base upstream/main --head HEAD --out var/ci-local/ops-201
```

Yaklaşık 1 dakika sürer. Beklenen son satır: `Local preview: PASS`. Raporlar `var/ci-local/ops-201/` altındadır. Gate C tablosunda çözdüğünüz görevler `solved`, kalanlar `open` görünür.

### 6. Yerel kalite kapısı: BLOCK (zorunlu)

Eğitim amaçlı secret içeren PR B1'i **yerelde, ayrı bir dalda** deneyin:

```bash
git switch -c pr-b1 upstream/main
git apply scenarios/security_cases/ci/secret_change.patch
git add -A
git commit -m "PR B1: shift alerts (training, do not merge)"
python scripts/run_quality_gate_locally.py --base upstream/main --head HEAD --out var/ci-local/pr-b1
git switch ops-201/day3
git branch -D pr-b1
```

Beklenen: `Local preview: BLOCK`. Gate D: `opsdesk-api-token in app/shift_alerts.py:7 (fingerprint 9cdc16a4fe19)`. Token değeri çıktıda **yoktur**. Gate B'de depo taramasına dayanan bir test de kırmızıdır. Bu dalı push etmeyin.

### 7. PR açın (zorunlu)

```bash
git push origin ops-201/day3
```

GitHub'da fork'unuzun sayfasında **Compare & pull request**'e basın. Base: `Kairuorg/opsdesk_e2e` · `main`, compare: `ops-201/day3`. Açıklama, şablondaki kanıt listesiyle gelir; doldurun:

- `python -m pytest` özeti (geçen, beklenen hata, regresyon)
- Yerel kalite kapısı kararı ve Gate C'deki solved/open sayıları
- Lab 3 AI review raporunun modu (`mock`) ve bunun karar vermediği
- Bilinen riskler, açık kalan görevler

Organizasyon dışından gelen PR'larda eğitmen **"Approve and run"** demeden Actions başlamaz.

### 8. GitHub Actions sonucunu inceleyin (zorunlu)

PR → **Checks** → `quality-gate` → özet tablo. Üç iş görürsünüz: `gates-security`, `gates-tests`, `quality-gate`. Zorunlu kontrol yalnızca `quality-gate`'tir. Ayrıntılı JSON raporlar: **Summary → Artifacts → `quality-gate-reports`**.

Sonuç BLOCK ise nedeni özet tablonun altındaki "Why it is blocked" bölümündedir. Düzeltin, commit edin ve aynı dala yeniden push edin: kontroller kendiliğinden yeniden çalışır.

### 9. İleri seviye

- **PR B2 (bağımlılık) yerelde:** Adım 6'daki akışı `pr-b2` dalı ve `--out var/ci-local/pr-b2` ile, `git apply` yerine şu komutla tekrarlayın:

  ```bash
  python -c "from pathlib import Path; src = Path('scenarios/security_cases/supply_chain/risky_change.txt').read_text(); Path('requirements.txt').open('a').write(''.join(l + chr(10) for l in src.splitlines() if not l.startswith('#')))"
  ```

  Beklenen: Gate E BLOCK; Gate A–C "çalışmadı". Riskli dosya **hiç kurulmadı**.
- **AI review'un kararı değiştiremediğini görün:** Adım 5'teki yerel raporları kanıt olarak verin:

  ```bash
  python -m agent.review --repo . --base upstream/main --head HEAD --tests var/ci-local/ops-201/test-results.json --ci-reports var/ci-local/ops-201 --out var/ai-review-with-ci.json
  ```

  `var/ai-review-with-ci.md` dosyasında `CI quality gate: PASS` satırını ve `ci_gate` alanını görün. Mock yanıt OPS-201 notifier değişikliği için hazırlanmış örnek bir yanıttır; bu yüzden bulguları sizin diff'inizde doğrulanamaz ("unverified"). Bu da doğrulamanın işe yaradığını gösterir.

## Öğrencinin tamamlayacağı görev

| Görev | Tür | Testler |
|---|---|---|
| A — webhook URL secret kuralı | Zorunlu | `lab_d3_s4` · 6 test |
| B — OPS-201 düzeltmesi | Zorunlu | `ops201` · 7 test |
| Yerel kalite kapısı: kendi dalınız PASS, PR B1 BLOCK | Zorunlu | — |
| PR açmak ve Actions sonucunu okumak | Zorunlu | — |
| B1 ve B2 PR'larının GitHub'da engellenmesi; ruleset ve kapalı merge düğmesi | Eğitmen gösterimi | — |
| PR B2 yerelde; AI review + CI kanıtı | İleri seviye | — |

## Beklenen testler

| Grup | Testler | Başlangıç → görev sonrası |
|---|---|---|
| `lab_d3_s4` | `test_webhook_url_rule_detects_generated_examples` (5 parametre), `test_webhook_rule_ignores_urls_without_credentials` | 6 kırmızı → 6 yeşil |
| `ops201` | `test_severity_filter_returns_only_requested_level` (4 parametre), `test_critical_filter_matches_shift_dashboard`, `test_unsupported_severity_is_rejected`, `test_severity_filter_is_applied_in_the_database_query` | 7 kırmızı → 7 yeşil |
| Temel | `tests/test_security.py` secret testleri, `tests/test_api.py` diğer API testleri, `tests/test_quality_gate.py` | yeşil → **yeşil kalmalı** |

## Başarı kriterleri

- `python -m pytest -m "ops201 or lab_d3_s4"` → `13 passed`; `python -m pytest` → regresyon yok.
- Yerel kapı: kendi dalınız **PASS**, PR B1 **BLOCK** ve engelleme nedeni token değeri olmadan açıklanmış.
- PR açıldı; `quality-gate` kontrolü çalıştı ve sonucunu açıklayabiliyorsunuz.
- PR açıklamasında test ve güvenlik kanıtları var.

## Hata durumunda kontrol edilecekler

| Belirti | Kontrol |
|---|---|
| `refused ref name` | `--base upstream/main --head HEAD` yazdınız mı? `git fetch upstream` yapıldı mı? |
| Yerel kapı Gate B'de `missing` diyor | Bir testi silmiş, yeniden adlandırmış ya da toplanamaz hâle getirmiş olabilirsiniz |
| Yerel kapı Gate D BLOCK, ama secret eklemediniz | Raporunuza ya da bir dosyaya token benzeri bir değer kopyaladınız mı? Bulgunun dosya ve satırına bakın |
| Gate `integrity` BLOCK | `.github/`, `ci/`, `tests/conftest.py`, `tests/labs.py`, `pyproject.toml` gibi kapı dosyalarını değiştirdiniz ya da eklediğiniz Python satırları pytest eklentisi/hook'u gibi görünüyor ("test-harness manipulation"). Geri alın ya da eğitmene gösterin |
| `git switch` reddediyor | Çalışma ağacında commit edilmemiş değişiklik var: önce commit edin |
| `git push` kimlik doğrulama hatası | Preflight adım 7 |
| Actions hiç başlamadı | Eğitmenin "Approve and run" onayı bekleniyor |
| API'de düzeltme görünmüyor | Sunucuyu yeniden başlattınız mı? (`--reload` olmadan kod değişikliği yüklenmez) |

## Oturum sonunda elde edilecek çıktı

- OPS-201 düzeltmesi ve webhook kuralı (commit edildi)
- `var/ci-local/ops-201/` altında yerel kapı raporları (PASS)
- `ops-201/day3` → `Kairuorg/opsdesk_e2e:main` PR'ı; `quality-gate` sonucu ve kanıtlı PR açıklaması
