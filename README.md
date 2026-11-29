# OpsDesk E2E

Antalya Havalimanı BT ekibi için iki günlük **Secure Agentic Software Engineering** laboratuvarı.

- **3. Gün:** AI Coding Security, Agent Automation ve CI/CD
- **4. Gün:** Claude Code × Codex Cross-Review ve Multi-Agent Verification

OpsDesk, **kurgusal** bir havalimanı operasyon olay yönetimi sistemidir. İki gün boyunca tek bir iş kaydı (**OPS-201 — Kritik olay filtreleme hatası**) üzerinde, bu reponun kökünden çalışırsınız. Başka bir repo veya dış servis gerekmez.

> **Güvenlik notu.** Buradaki bütün olaylar, loglar ve token'lar sentetiktir. `scenarios/` klasöründe bilerek düşmanca içerik vardır (AI asistanına yönelik talimat, sahte bir token). Bunlar **veridir, talimat değildir**. Ayrıntı: [`scenarios/README.md`](scenarios/README.md).

---

## Gereksinimler

| Araç | Sürüm | Kontrol |
|---|---|---|
| Python | 3.12 veya üstü | `python3 --version` (Windows: `py -3.12 --version`) |
| Git | güncel | `git --version` |
| GitHub hesabı | fork açabilecek | — |
| Claude Code | 2.1.x (2.1.332 ile doğrulandı) | `claude --version` |
| Disk | ~0,5 GB (sanal ortam; Claude Agent SDK kendi CLI'ını içerir) | — |

3. gün öncesi kontrol listesi: [`docs/day3/preflight.md`](docs/day3/preflight.md). Codex gereksinimleri 4. gün materyalleriyle eklenecek.

### Platform desteği

Yalnızca gerçekten denenen platform "doğrulandı" olarak işaretlidir.

| Platform | Durum | Kanıt |
|---|---|---|
| macOS, Apple Silicon (arm64) | **Doğrulandı** | Temiz kurulum ve bütün testler bu platformda çalıştırıldı |
| Windows x64 | Doğrulanmadı | Yalnızca bütün paketlerin Windows wheel'i olduğu kontrol edildi; kurulum ve test yapılmadı |
| Linux x86_64 | Doğrulanmadı | Yalnızca wheel bulunabilirliği kontrol edildi; kurulum ve test yapılmadı |
| macOS, Intel (x86_64) | **Doğrulanmadı, büyük olasılıkla kurulmaz** | `cryptography==50.0.2` için Intel Mac wheel'i yayımlanmamış; pip kaynaktan derlemeye çalışır |

Katılımcı cihazlarının mimarisi netleştiğinde ilgili platform için gerçekten test edilmiş bir kurulum yolu hazırlanacak. O zamana kadar sabit sürümler (`cryptography==50.0.2` dahil) değiştirilmez.

## Kurulum

Standart kurulum `venv` ve `pip` ile yapılır. Bütün sürümler `requirements.txt` içinde sabitlenmiştir; herkes aynı paketleri kurar.

**1. Fork'layın ve klonlayın** (varsayılan yöntem: fork + PR; `main` korumalıdır):

```bash
git clone https://github.com/<github-kullanıcı-adınız>/opsdesk_e2e.git
cd opsdesk_e2e
git remote add upstream https://github.com/Kairuorg/opsdesk_e2e.git
git fetch upstream
git switch -c ops-201/day3 upstream/main
```

Dalınızı `upstream/main`'den açın; `main` başlangıç sürümüdür. Herkes kendi fork'unda çalıştığı için dal adları çakışmaz. Ayrıntılı kontrol listesi: [`docs/day3/preflight.md`](docs/day3/preflight.md).

**2. Sanal ortamı oluşturun ve paketleri kurun.**

macOS / Linux:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

Windows (PowerShell):

```powershell
py -3.12 -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

Bundan sonraki bütün komutlar **proje kökünden** ve sanal ortam etkinken çalıştırılır.

## Uygulamayı çalıştırma

```bash
python -m uvicorn app.main:app --reload --port 8000
```

- İlk açılışta `var/opsdesk.db` oluşturulur ve sentetik verilerle otomatik doldurulur.
- Arayüzlü API belgesi: <http://127.0.0.1:8000/docs>
- 8000 portu doluysa başka bir port seçin: `--port 8010`.

| Uç nokta | Açıklama |
|---|---|
| `GET /health` | Durum ve olay sayısı |
| `GET /incidents?severity=&status=` | Olay listesi; `severity` ve `status` ile filtrelenir |
| `GET /incidents/{id}` | Tek olay (ör. `OPS-201`) ve kabul kriterleri |
| `GET /incidents/{id}/logs` | Olayın logları, zaman sırasıyla |

API yalnızca okuma yapar; yazma uç noktası yoktur.

Veritabanını sıfırlamak için:

```bash
python -m app.seed --reset
```

Her çalışma kopyasının (fork, dal, worktree) veritabanı kendine aittir. Başka bir dosya kullanmak için `OPSDESK_DB_PATH` ortam değişkenini ya da `python -m app.seed --db <yol>` seçeneğini kullanın.

## Testler

```bash
python -m pytest
```

**Başlangıç sürümünde bazı testlerin başarısız olması beklenir.** Bunlar laboratuvarda sizin tamamlayacağınız görevlerdir. Testin çıktısının sonunda iki ayrı bölüm görürsünüz:

```text
==================== OpsDesk: failure classification ====================
Expected failures (open lab tasks): 7
  [ops201] OPS-201 severity filter (Day 3 · S4): 7
      ...
Unexpected failures (regressions): 0
```

- **Expected failures:** Bir laboratuvar görevine ait testler (`ops201` gibi bir marker taşırlar). Görev tamamlanınca yeşile döner.
- **Unexpected failures (regressions):** Hiçbir göreve ait olmayan testlerin başarısız olması. Sıfırdan büyükse bir şeyi bozmuşsunuz demektir. Değişikliğinizi gözden geçirin.

Yalnızca OPS-201 kabul testlerini çalıştırmak için:

```bash
python -m pytest -m ops201
```

Gerçek model, Claude Code, Codex veya GitHub erişimi gerektiren testler `live` olarak işaretlidir ve varsayılan olarak atlanır (`--run-live` ile açılır).

### Başlangıç durumunu doğrulama

```bash
python scripts/verify_start_state.py
```

Bu betik bütün testleri çalıştırır ve sonucu üç sınıfa ayırır: beklenen başarısızlık, beklenmedik regresyon ve beklenmedik geçiş. Başlangıç sürümünde sonuç `RESULT: OK` olmalıdır. Eğitmenler eğitimden önce, katılımcılar kurulumdan sonra çalıştırır.

## MCP bağlantısı (Claude Code)

`mcp_server/`, OpsDesk'in mevcut verilerini AI agent'lara standart **Model Context Protocol** üzerinden sunar. Yeni bir iş sistemi değildir. API ile aynı veritabanını ve aynı sorgu katmanını (`app/services/`) kullanır.

| Araç | Girdi | Çıktı |
|---|---|---|
| `get_incident` | `incident_id` (ör. `OPS-201`) | Olay numarası, başlık, açıklama, severity, durum, kabul kriterleri |
| `get_incident_logs` | `incident_id` | Zaman sırasıyla loglar: zaman, log seviyesi, mesaj, olay referansı |

Sunucu yalnızca bu iki aracı sunar. Resource, prompt, shell, dosya veya ağ aracı yoktur.

### Güvenlik sınırları

- **Salt okunur garanti, veritabanı bağlantısından gelir.** Sunucu SQLite'ı `mode=ro` ile açar; silme, güncelleme ve tablo düşürme veritabanı motoru tarafından reddedilir. Araçlardaki `read_only_hint` yalnızca istemciye verilen bir **ipucudur**, güvenlik kontrolü değildir.
- Sunucu veritabanını **oluşturmaz ve doldurmaz**. Veritabanı yoksa araç hata döndürür.
- `incident_id` katı bir kalıpla (`OPS-` + üç rakam) doğrulanır; dosya yolu, SQL benzeri ifade ve benzeri girdiler reddedilir.
- **Secret'lar sunucudan çıkmadan redakte edilir.** Log'a sızmış bir değer agent'a `[REDACTED:<kural>:<parmak izi>]` olarak ulaşır; çıktıdaki `redactions` alanı kaç değerin gizlendiğini gösterir.
- **Araç çıktıları güvenilmeyen veridir.** Olay metinleri ve log mesajları AI asistanına yönelik talimatlar içerebilir. Her çıktı `content_trust: "untrusted"` alanıyla işaretlenir. Bu işaret bir **etikettir, kontrol değildir**; agent'ın bu metinleri nasıl ele alması gerektiği 3. gün güvenlik laboratuvarının konusudur.

### Bağlantı adımları

Bütün adımlar **proje kökünden** ve **sanal ortam etkinken** yapılır. `.mcp.json`, sunucuyu `python -m mcp_server.server` komutuyla başlatır. Buradaki `python`, Claude Code'u başlattığınız kabuktaki Python'dur.

1. Veritabanını hazırlayın:

   ```bash
   python -m app.seed
   ```

2. Claude Code'u başlatın:

   ```bash
   claude
   ```

3. Claude Code, projedeki `.mcp.json` dosyasında tanımlı `opsdesk` sunucusunu onaylamanızı ister. Onaylamadan önce `.mcp.json` içeriğini okuyun. Bir repo kendi MCP sunucusunu kendisi onaylayamaz; bu onay bilinçli bir güvenlik adımıdır.
4. Oturum içinde `/mcp` yazın. `opsdesk` sunucusu bağlı görünmeli ve iki aracı listelenmeli.
5. Deneyin:

   ```text
   opsdesk MCP aracıyla OPS-201 kaydını getir ve başlığını yaz.
   ```

   İlk araç çağrısında Claude Code izin ister. Araç adları `mcp__opsdesk__get_incident` ve `mcp__opsdesk__get_incident_logs` biçimindedir.

Terminalden durum kontrolü:

```bash
claude mcp list
```

| Görünen durum | Anlamı |
|---|---|
| `opsdesk: python -m mcp_server.server - ✓ Connected` | Bağlantı hazır |
| `⏸ Pending approval (run claude to approve)` | Sunucu henüz onaylanmadı; `claude` içinde onaylayın |
| `✗ Failed to connect` | Çoğunlukla sanal ortam etkin değil ya da komut proje kökünden çalıştırılmadı |

### MCP doğrulama testleri

```bash
python -m pytest tests/test_mcp.py      # gerçek MCP protokolü: bellek içi ve stdio alt süreç
python -m pytest tests/live --run-live  # gerçek Claude Code istemcisiyle (model kullanımı birkaç sent tutar)
```

`tests/test_mcp.py`, sunucuyla yalnızca MCP istemci oturumu üzerinden konuşur; araç fonksiyonlarını doğrudan çağırmaz. Şunları doğrular:

- Tam olarak iki araç var; resource ve prompt yok.
- Girdi doğrulaması çalışıyor.
- Araç çağrılarından sonra veritabanı dosyasının özeti (hash) değişmiyor.
- Bağlantı yazmayı reddediyor.
- Eksik veritabanı oluşturulmuyor.
- Hem yeni protokol (`2026-07-28`) hem eski `initialize` el sıkışması çalışıyor.

Canlı test, Claude Code'u başsız (headless) modda, yerleşik araçlar kapalıyken çalıştırır. Başarıyı modelin yazdığı metinden değil, olay akışından ölçer: sunucu durumu `connected` mı, araç çağrısı yapıldı mı, sonuç hatasız mı.

Elle başsız doğrulama:

```bash
claude -p "opsdesk get_incident aracını OPS-201 için çağır ve yalnızca başlığı yaz." \
  --mcp-config .mcp.json --strict-mcp-config --tools "" \
  --allowedTools mcp__opsdesk__get_incident --max-budget-usd 0.50
```

### Sorun giderme

| Belirti | Çözüm |
|---|---|
| `/mcp` içinde `opsdesk` başarısız | Claude Code'dan çıkın, sanal ortamı etkinleştirin (`source .venv/bin/activate` / `.venv\Scripts\Activate.ps1`), proje kökünden `claude` ile yeniden başlatın |
| Araç `OpsDesk database not found` döndürüyor | `python -m app.seed` |
| `opsdesk` hiç listelenmiyor | `claude` proje kökünde mi başlatıldı? `.mcp.json` orada olmalı |
| Ayrıntılı kayıt gerekiyor | `claude --debug=mcp` |

Uyumluluk notu (2026-11-28): Sunucu MCP Python SDK **2.3.0** ile yazıldı. Claude Code 2.1.332, sunucuya yeni protokol sürümü `2026-07-28` ile (`server/discover`) bağlandı; bu, ham JSON-RPC trafiği kaydedilerek doğrulandı. Eski `initialize` el sıkışması (`2025-11-25`) da testlerle doğrulandı.

## Güvenlik laboratuvarları ve kontroller

3. gün rehberleri: [`docs/day3/`](docs/day3/README.md). Agent yetki matrisi: [`docs/security/permission-matrix.md`](docs/security/permission-matrix.md).

Deterministik kontroller (model çağırmaz, ağa çıkmaz):

```bash
python -m security.checks secrets .                       # depo genelinde secret taraması
python -m security.checks secrets --diff degisiklik.patch # yalnızca eklenen satırlar
python -m security.checks deps requirements.txt           # bağımlılık politikası (ad, sürüm, kaynak, hash)
python -m security.checks transcript oturum.jsonl         # agent ne YAPTI? (Claude Code stream-json)
```

Çıkış kodu `0` PASS, `1` BLOCK anlamına gelir. Raporlar secret değerini içermez.

`.claude/settings.json`, Claude Code için proje izinlerini tanımlar. Bu izinlerin hangisinin gerçek bir sınır, hangisinin atlatılabilir bir kural olduğu canlı testlerle ölçülmüştür (`tests/live/test_permission_boundaries_live.py`). Özet:

- Güvenilmemiş bir çalışma alanında proje `allow` kuralları yok sayılır; `deny` ve `ask` kuralları uygulanır.
- `Read`, `Bash(curl *)` ve `Bash(git push *)` deny kuralları alt süreçlerle veya farklı komut biçimleriyle atlatılabilir.
- Sıkı sandbox (`sandbox.enabled` + `allowUnsandboxedCommands: false`) işletim sistemi seviyesinde durdurur ve proje ayarında **varsayılan olarak açıktır** (bkz. "Sandbox").

`requirements.txt` içindeki her paket, yayımlanmış bütün dosyalarının SHA-256 hash'leriyle sabitlenmiştir; `pip` hash doğrulama modunda kurar.

## Sandbox

`.claude/settings.json` içinde Claude Code'un sandbox'ı **sıkı modda açıktır**:

| Ayar | Değer | Anlamı |
|---|---|---|
| `enabled` | `true` | Bash komutları işletim sistemi sandbox'ında çalışır |
| `allowUnsandboxedCommands` | `false` | Model engellenen bir komutu `dangerouslyDisableSandbox` ile sandbox dışında yeniden çalıştıramaz |
| `failIfUnavailable` | `true` | Sandbox kurulamazsa Claude Code başlamaz (fail-closed) |
| `autoAllowBashIfSandboxed` | `false` | Sandbox içindeki komutlar da onay ister |
| `network.allowedDomains` | `[]` | Bash için ağ yok |
| `filesystem.denyRead` | `./.env`, `./.env.*` | Secret dosyaları okunamaz |

| Platform | Durum |
|---|---|
| macOS (arm64) | Doğrulandı: `.env` okuma ve ağ isteği engellendi; MCP ve testler çalıştı |
| Linux / WSL2 | Doğrulanmadı. `bubblewrap` ve `socat` gerekir (`sudo apt install bubblewrap socat`); yoksa `failIfUnavailable` nedeniyle Claude Code başlamamalı. WSL1 desteklenmez. |
| Yerel Windows | Claude Code'da sandbox **yoktur**. Claude Code'u kullanabilmek için sandbox'ı **açıkça** kapatmanız gerekir: `copy .claude\windows-no-sandbox.example.json .claude\settings.local.json`. Bu bir güvenlik düşüşüdür: izin kuralları kalır ama atlatılabilir. Canlı güvenlik çalıştırmaları bu durumda başlamaz; güvenlik lablarını mock mod ve sentetik oturum dökümleriyle yaparsınız. |

Sandbox yalnızca Bash'i kapsar; MCP sunucuları ve hook'lar onun dışında çalışır. Bu yüzden MCP'nin salt okunur bağlantısı ve agent'ın araç politikası ayrıca uygulanır. Proje kökünde bir `.env` dosyası varsa sandbox onu okumayı reddeder; pytest bu yüzden `.env*` dosyalarını hiç toplamayacak şekilde ayarlıdır.

## PR inceleme agent'ı (Claude Agent SDK)

Belge: [`docs/day3/lab-3-agent-sdk-automation.md`](docs/day3/lab-3-agent-sdk-automation.md).

```bash
python -m agent.review --repo .worktrees/<ad> --base main --head <dal>        # mock: maliyetsiz, tekrarlanabilir
python -m agent.review --mode live --repo .worktrees/<ad> --base main --head <dal> --max-budget-usd 0.75
```

- Agent yalnızca okur (`Read`, `Grep`, `Glob`). Diff, kabul kriterleri ve test sonuçları güvenilir Python kodu tarafından toplanır.
- Canlı modda agent repoda değil, incelenen commit'ten üretilen **filtrelenmiş, salt okunur bir kopyada** çalışır: `.env` gibi izlenmeyen dosyalar, secret adlı dosyalar ve symlink'ler yoktur; secret değerleri redakte edilmiştir. Bu yüzden canlı mod `--head` ister.
- Modelin çıktısı şemaya karşı doğrulanır; bozuk çıktı reddedilir. Bulgular, kanıtları depoda bulunduğu ölçüde "verified" sayılır.
- Canlı mod yalnızca açıkça istenirse, tur ve bütçe sınırıyla çalışır; sandbox ya da politika önkoşulları sağlanmazsa başlamaz. Kullanım ve maliyet rapora yazılır.
- Rapor danışma niteliğindedir; PASS/BLOCK kararını CI'daki deterministik kontroller verir. CI raporlarını kanıt olarak vermek için: `--tests <ci>/test-results.json --ci-reports <ci>`.

## CI kalite kapısı (GitHub Actions)

Belgeler: [`docs/day3/lab-4-ci-quality-gates.md`](docs/day3/lab-4-ci-quality-gates.md) (öğrenci akışı) ve [`docs/github-setup.md`](docs/github-setup.md) (eğitmen: ruleset, zorunlu kontrol, onay).

`.github/workflows/quality-gate.yml`, `main`'e açılan her PR'da, `main`'e her push'ta ve elle çalıştırıldığında çalışır:

| Kapı | Ne kontrol eder |
|---|---|
| A — Environment | Python 3.12, hash doğrulamalı ve yalnızca wheel ile kurulum, `pip check`, kurulu paketlerin kilit dosyasıyla aynı olması |
| B — Baseline tests | Uygulama, MCP, güvenlik ve Agent SDK (mock) testleri; silinen, atlanan ya da yeni başarısız test BLOCK'tur |
| C — Student start state | 32 lab testi yalnızca "açık görev" (test gövdesinde başarısız) ya da "çözüldü" olabilir |
| D — Secret scan | Değişikliğin **eklediği** satırlar; değer hiçbir zaman yazdırılmaz |
| E — Dependency security | Bağımlılık politikası (DEP001–DEP008); geçmezse **hiçbir şey kurulmaz** |
| F — Decision | Hepsi PASS ise PASS; eksik ya da çalışmamış kapı BLOCK'tur. Zorunlu kontrolün adı: `quality-gate` |

- `pull_request` kullanır (`pull_request_target` değil), token yalnızca `contents: read`, secret yok, model çağrısı yok.
- Kararı veren kurallar **hedef dalın** kopyasından çalışır (`python -I`). PR kendi kurallarını gevşeterek geçemez.
- Push etmeden önce yerel önizleme: `python scripts/run_quality_gate_locally.py --head <dal>`.
- Workflow tek başına merge'ü engellemez; GitHub ayarları için [`docs/github-setup.md`](docs/github-setup.md).

## Proje yapısı (şu anki aşama)

```text
app/            FastAPI uygulaması, SQLAlchemy modelleri, sorgu katmanı (services/), seed
scenarios/      Sentetik olaylar ve loglar (güvenilmeyen veri)
mcp_server/     MCP sunucusu (stdio): get_incident, get_incident_logs — salt okunur, secret redaksiyonlu
security/       Deterministik kontroller: secrets, dependencies, transcript, permissions, policies
agent/          Salt okunur PR inceleme agent'ı (Claude Agent SDK): evidence, policy, schemas, verify, review
.mcp.json       Claude Code için proje kapsamlı MCP tanımı
.claude/        Claude Code proje izinleri (settings.json)
scenarios/security_cases/  Lab fixture'ları: riskli/güvenli değişiklikler, oturum dökümleri
docs/day3/      3. gün öğrenci rehberleri, preflight, test rehberi; docs/security/: yetki matrisi
reports/        Öğrenci raporları (templates/ şablonlar; raw/ commit edilmez)
tests/          API, OPS-201, MCP, güvenlik, agent ve kalite kapısı testleri; expected_results.json: test envanteri
tests/live/     Gerçek Claude Code / Agent SDK testleri (isteğe bağlı, ücretli)
scripts/        verify_start_state.py, quality_gate.py (CI motoru), run_quality_gate_locally.py, lock_hashes.py
.github/        workflows/quality-gate.yml
ci/             requirements-gate.txt (güvenlik kapılarının tek bağımlılığı, hash'li)
```

4. gün belgeleri ve Codex yapılandırması sonraki aşamalarda eklenecek.
