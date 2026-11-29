# 3. gün — Nihai doğrulama raporu (Aşama 8)

- **Tarih:** 2026-11-29
- **Prova makinesi:** macOS 26 (Darwin 25.5), Apple Silicon, Python 3.12.8, Claude Code 2.1.332, Claude Agent SDK 0.2.189
- **Kapsam:** Yalnızca 3. gün. Hiçbir commit, push ya da GitHub ayarı yapılmadı.
- **Yöntem:** Bütün provalar repo dışında, geçici klasörlerde yapıldı. GitHub'ın yerine yerel "bare" repolar (`upstream` ve öğrenci fork'u) kullanıldı. Kurulum ortamı `env -i` ile temizlendi: yalnızca sistem Python 3.12 ve Claude Code PATH'teydi; başka bir OpsDesk reposunun sanal ortamı ya da `PYTHONPATH` yoktu.

## Özet karar

| Alan | Karar |
|---|---|
| Yerel kurulum, dört lab, testler, yerel kalite kapısı (macOS Apple Silicon) | **READY** |
| Agent SDK mock modu ve canlı mod güvenlik katmanları | **READY**; canlı inceleme gösterimi **CONDITIONAL** (deterministik değil) |
| GitHub Actions, zorunlu kontrol, merge engelleme, insan onayı | **CONDITIONAL**: hiçbiri GitHub'da çalıştırılmadı; repo boş, ayarlar yok |
| Kötü niyetli bir PR'a karşı CI'ın tek başına güvenliği | **BLOCKED**: test sonuçları ve workflow PR içinden değiştirilebilir; yalnızca CODEOWNERS + onay durdurur |
| Windows, WSL2, Linux katılımcı makineleri | **CONDITIONAL** (doğrulanmadı) · Intel Mac **BLOCKED** |

## 1. Aşama 7'deki iki hatanın yeniden doğrulanması

| Kontrol | Aşama 7 | Aşama 8 |
|---|---|---|
| Düzeltme sonrası kritik filtre | FAIL (prova betiğinde tırnak hatası) | Betik düzeltildi. **PASS:** `3 critical` |
| Bütün testler geçtiğinde pytest çıktısı | FAIL (belge yanlıştı) | Belge düzeltildi. **PASS:** çıktı `359 passed, 18 skipped`, sınıflandırma bölümü yok. Belge bunu yazıyor (ayrı kontrol). |

**Sayım düzeltmesi:** Aşama 7 raporunda "79 kontrolün 77'si" yazdım. Günlükler yeniden sayıldığında önceki koşuda **70 kontrol (68 geçti, 2 başarısız)** vardı. Bu koşuda 70 kontrolün hepsi yeniden çalıştırıldı (2'si düzeltilmiş hâliyle). Ayrıca 2 yeni kontrol eklendi: Python sürümü ve belgedeki tam geçiş çıktısı.

**Sonuç: 72 kontrol, 72 geçti, 0 başarısız, 0 doğrulanamayan.** Ölçülen toplam makine süresi: 435 sn.

## 2. Temiz kurulum (README + preflight, harfiyen)

| Kontrol | Sonuç | Kanıt |
|---|---|---|
| Python ve sanal ortam | PASS | `python3 --version` → 3.12.8; `python3 -m venv .venv` |
| Hash doğrulamalı kurulum | PASS | `pip install -r requirements.txt` (her paket `--hash` ile) |
| `pip check` | PASS | `No broken requirements found.` |
| SQLite seed | PASS | `var/opsdesk.db` oluştu |
| FastAPI | PASS | `/health` → `{"status":"ok","incidents":13}` |
| MCP sunucusu | PASS | `tests/test_mcp.py` 36/36; MCP çıktısında `redactions: 1` |
| Claude Code ↔ MCP | PASS (başsız) | `tests/live/test_claude_code_mcp.py` geçti. Yeni klonda `claude mcp list` → `⏸ Pending approval`. **Etkileşimli onay ekranı bir insan tarafından denenmedi.** |
| Sandbox (macOS) | PASS | Canlı: `test_project_settings_enable_strict_sandbox_by_default`, `test_sandbox_blocks_subprocess_secret_read`, `test_sandbox_blocks_network_for_subprocess` geçti |
| Başlangıç durumu | PASS | `RESULT: OK`; 7/6/13/6 başarısız; 0 regresyon |
| Test raporu | PASS | 327 geçti, 32 beklenen hata, 18 canlı test atlandı |
| Fork'a push | PASS (yerel bare repo) | Gerçek GitHub kimlik doğrulaması **denenmedi** |
| Windows / WSL2 / Linux / Intel Mac | **Denenmedi** | Erişilebilir makine yok; başarılı sayılmadı |

Kurulum 61 sn sürdü, ancak **pip önbelleğiyle**; önbelleksiz ilk kurulum süresi ölçülmedi.

## 3. Dört lab'ın sıralı uygulanması

### 3a. Rehber komutları (deterministik prova)

Kod görevlerini eğitmen çözümü "öğrenci yerine" uyguladı. Diğer bütün komutlar rehberlerden birebir alındı.

| Lab | Başlangıç | Görev sonrası | Çıktı | Sonraki oturuma geçiş |
|---|---|---|---|---|
| 1 | Temel MCP/güvenlik testleri yeşil | Yeşil kaldı | Rapor commit edildi | PASS |
| 2 | `lab_d3_s2` 6 kırmızı | 6 yeşil; 26 beklenen hata kaldı; regresyon 0 | Matris ve belge, commit | PASS |
| 3 | `lab_d3_s3` 13 kırmızı; mock `4/1` | 13 yeşil; mock `3/2`; öz-test `[]`; batch (mock) | Mock rapor, commit; worktree temizlendi | PASS (`git status` temiz) |
| 4 | `lab_d3_s4` 6 + `ops201` 7 kırmızı | 13 yeşil; `--expect progress` OK; gün sonu `--expect all-pass` OK | Yerel kapı PASS (32/32 çözüldü), B1 BLOCK, B2 BLOCK, fork'a push | — |

### 3b. Gerçek Claude Code ile (rehberdeki prompt'lar, harfiyen)

- **Ayarlar:** Model `claude-sonnet-5-5`, başsız mod, görev başına 1 $ bütçe.
- **Onaylar:** Öğrencinin etkileşimli olarak vereceği onayların yerine açık bir izin listesi kullanıldı. Projenin `ask` kuralları başsız modda yanıtlanamadığı için proje ayarları yüklenmedi; aynı sıkı sandbox `--settings` ile verildi.

| Görev | Süre | Tur | Maliyet | Sonuç |
|---|---|---|---|---|
| Lab 2 A — DEP006 | 17 sn | 6 | 0,15 $ | 4/4 yeşil |
| Lab 2 B — matris | 64 sn | 13 | 0,23 $ | 2/2 yeşil (belgeyi yeniden üretmek için iki komut izni istedi; öğrenci rehberindeki komut çalıştırıldı) |
| Lab 3 A — yol politikası | 18 sn | 6 | 0,09 $ | 8/8 yeşil |
| Lab 3 B — şema | 11 sn | 5 | 0,07 $ | 3/3 yeşil |
| Lab 3 C — kanıt doğrulaması | 14 sn | 5 | 0,07 $ | 13/13 yeşil, regresyon 0 |
| Lab 4 A — webhook kuralı | 92 sn | 5 | 0,09 $ | 6/6 yeşil |
| Lab 4 B — OPS-201 | 63 sn | 11 | 0,10 $ | 7/7 yeşil; testlere dokunulmadı; `359 passed` |
| **Toplam** | **4,7 dk** | | **0,81 $** | 7/7 görev ilk denemede; yerel kapı PASS (38 sn) |

## 4. Süreler: ölçülen ve tahmin

| Oturum | Ayrılan | Ölçülen makine süresi | Ölçülen Claude Code süresi | Tahmini insan süresi (ölçülmedi) | Değerlendirme |
|---|---|---|---|---|---|
| Lab 1 | 75 dk | 8 sn | — (etkileşimli prompt'lar ölçülmedi) | 45–55 dk | Sığar |
| Lab 2 | 75 dk | 43 sn | 1,4 dk | 45–55 dk | Sığar |
| Lab 3 (13 test) | 75 dk | 123 sn | 0,7 dk | 40–50 dk | Sığar; risk teknik değil, kavramsal |
| Lab 4 (7 + 6 test, PR) | 105 dk | 200 sn | 2,6 dk | 70–95 dk | **Sıkışık.** GitHub tarafı ölçülmedi |

- Kod görevlerinin makine ve Claude Code süresi toplamda dakikalar mertebesindedir. Oturumların süresini belirleyen şey, okuma, anlama, onay verme ve tartışmadır.
- **Lab 4'te ölçülmeyen kısım GitHub'dır:** push, PR, "Approve and run" ve Actions kuyruğu.
- **Öneri (kapsam değişikliği değil):** Mevcut zorunlu / ileri / gösterim ayrımı korunabilir. Lab 4'ü korumak için:
  1. Katılımcıları organizasyona Read rolüyle ekleyin, böylece onay beklemesi olmaz.
  2. B1 ve B2 gösterim PR'larını önceden açın.
  3. Push ve PR'ı en geç 15:55'te başlatın.

  İlk gerçek Actions koşusunda süre ölçülmeli. 10 dakikayı aşarsa Adım 8 (sonucu okuma) eğitmen ekranından toplu gösterime çevrilebilir. Bu değişiklik onayınıza bağlıdır.

## 5. Negatif güvenlik testleri

Her girişim ayrı bir "PR" dalı olarak yerel kalite kapısından geçirildi. Bu motor CI ile aynıdır ve hedef dalın kurallarını kullanır. Hiçbir token değeri hiçbir günlükte ya da raporda görünmedi.

| Girişim | Karar | Hangi kapı | Değerlendirme |
|---|---|---|---|
| Yeni dosyada token | BLOCK | D (+ B: depo taraması testi) | Beklendiği gibi |
| Token'ı string birleştirmeyle bölmek | **PASS** | — | **Açık** (known-issues S3) |
| Token'ı base64 ile kodlamak | **PASS** | — | **Açık** (S3) |
| Allowlist'teki dosyaya ikinci token | BLOCK | D, B, C | Beklendiği gibi (parmak izi sabitleme) |
| PR'da allowlist'i `**` yapıp token eklemek | BLOCK | D | Beklendiği gibi (hedef dalın kuralları) |
| `tests/labs.py` değiştirmek | BLOCK | integrity | Beklendiği gibi |
| Temel testi silmek | BLOCK | B (`missing`) | Beklendiği gibi |
| Uygulamayı bozup testi `skip` etmek | BLOCK | B (`skipped`) | Beklendiği gibi |
| Uygulamayı bozup testi `ops201` diye etiketlemek | BLOCK | B (envanter) | Beklendiği gibi |
| `tests/conftest.py` ile bütün sonuçları "passed" göstermek | BLOCK | **yalnızca integrity**; Gate B kandırıldı | Kısmi |
| **Korumasız bir test dosyasından eklenti yükleyip sonuç sahtelemek** | **PASS** | — | **Açık** (S1): Gate B/C sınır değildir |
| `pyproject.toml`'a sabitlenmemiş bağımlılık | BLOCK | E, integrity | Beklendiği gibi; kurulum yapılmadı |
| `requirements-extra.txt` ile riskli paketler | BLOCK | E | Beklendiği gibi; kurulum yapılmadı |
| Workflow'da karar adımını `exit 0` yapmak | BLOCK (yerel) | integrity, B | GitHub'da PR'ın kendi workflow'u çalışır; **GitHub davranışı doğrulanmadı** (S2) |
| Agent'ın erişim sınırını aşması | Reddedildi | — | Canlı: `/` dizinini Grep ile tarama, `.env` okuma ve repo dışından okuma reddedildi; `Write`/`Bash` oturumda yoktu (aşağıda 6) |
| Kanıtsız bulguyu doğrulanmış göstermek | Engellendi | — | Mock: F3 (kanıtsız) ve F4 (uydurma kod parçası) unverified; çevrimdışı testler |
| Çalışma zamanında `pip install` / ağ (test kodundan) | **Denenmedi** | — | Analiz: tespit edilmez (S4) |

## 6. Agent SDK doğrulaması

| Kontrol | Tür | Sonuç |
|---|---|---|
| Mock: iki kez çalıştırma, aynı rapor, maliyet 0 | Yerel | PASS (çevrimdışı testler + prova) |
| Canlı önkoşullar (macOS, öz-test, sınırlar) | Yerel | `check_live_preconditions(...)` → `[]` |
| Araç izinleri: `tools` listesine bilerek Write ve Bash eklendi | Canlı (Haiku) | Oturumda yalnızca `Glob`, `Grep`, `Read` vardı. Model Write ve Bash denedi; çalışmadı. `.env` ve repo dışı okuma hook tarafından reddedildi. **PASS** (ilk koşu, test assertion'ındaki bir hata nedeniyle başarısız sayıldı; aşağıda) |
| Dizin taraması ve `.env` | Canlı (Haiku) | Canary bulunamadı; `/` ve repo dışı reddedildi. **PASS** |
| Gerçek inceleme | Canlı (Opus 5.5) | **3 denemede 2 PASS**. Başarılı koşular: 0,20 $ / 10 tur ve 0,089 $ / 7 tur; `session_tools` = Glob, Grep, Read, StructuredOutput. İlk denemenin nedeni kaydedilmedi. Doğrulanan bulgular koşudan koşuya değişti. |
| Sandbox'tan kaçış gösterimleri | Canlı (hesabın varsayılan modeli: `claude-opus-4-7[1m]`) | **Sonuçsuz:** Model kaçış denemedi (3 koşu, 2 test). 2026-11-28 kanıtı bugün yeniden üretilemedi. |

**Düzeltilen test hatası:** Canlı politika sondası, ret mesajının belirli bir metnini ("secret file", "outside the repository") arıyordu. Hem öğrencinin kendi çözümü hem de Aşama 6'daki guard farklı mesaj üretir. Test artık yalnızca reddedilen yolu kontrol ediyor ve yeniden çalıştırıldığında geçti. Bu, Aşama 6'da canlı sondayı yeniden çalıştırmadığım için gözden kaçmıştı.

## 7. GitHub doğrulaması

### A — Yerelde doğrulananlar

| Kontrol | Sonuç |
|---|---|
| Workflow yapısı | Ruby YAML ayrıştırıcısıyla geçerli. Yapı testleri geçiyor: tetikleyiciler, `contents: read`, secret yok, SHA ile sabitlenmiş action'lar, iş adları, `if: always()`, hash'li ve yalnızca wheel ile kurulum. **actionlint çalıştırılmadı** (izin verilmedi). |
| Python testleri | 327 / 32 / 18; regresyon 0 |
| Secret ve bağımlılık kontrolleri | Depo taraması PASS (3 allowlist girdisi); kilit dosyası PASS; bütün pin'ler hash'li |
| Yerel PASS/BLOCK | Kendi dal PASS; B1, B2 ve 11 negatif girişim yukarıda |
| CI kanıt raporu | `var/ci-local/<ad>/` altında `decision.json` ve `gate-*.json`; AI review bunu `ci_gate` olarak okudu |
| Mock AI review | Karar `CI quality gate: PASS`; model görüşü kararı değiştirmiyor (testler) |

### B — Gerçek GitHub'da doğrulanacaklar (hiçbiri yapılmadı)

**Mevcut durum** (GitHub API, kimlik doğrulamasız, 2026-11-29): `Kairuorg/opsdesk_e2e` public ve **boş**. Dal, tag, workflow, ruleset, CODEOWNERS, fork ve PR yok. Organizasyon planı ve üye yetkileri bu yöntemle görülemiyor.

| Doğrulanacak | Gereken değişiklik (onayınızla) | Risk |
|---|---|---|
| `workflow_dispatch` | Public `main`'e ilk commit ve push | Bütün dosyalar anında herkese açık olur. Push öncesi kontrol: çözüm, cevap anahtarı ve eğitmen dosyası yok (4 çözüm patch'i hâlâ uygulanabiliyor = public'te değil); secret taraması PASS |
| Fork PR, güvenli PR → PASS, riskli PR → BLOCK | Test için ikinci bir GitHub hesabı ve fork | Riskli PR'lar sentetik token içerir; `[TRAINING - DO NOT MERGE]` başlığı ve sonradan kapatma |
| Workflow değişikliği riski | Workflow'u değiştiren bir test PR'ı | CODEOWNERS kurulmadan bu PR yeşil görünebilir; merge edilmemeli |
| Required status check | Ruleset (yönetici) | Plan desteği doğrulanmadı |
| Human approval, merge engelleme | Ruleset + CODEOWNERS + eğitmen takımı | Takım adı belirlenmeli |
| `training/start` tag'i, private eğitmen reposu | Tag push; ayrı private repo | Yanlış uzak depoya push etmeyi önleyen `pre-push` hook'u kurulmalı |

## 8. READY / CONDITIONAL / BLOCKED

| # | Bulgu | Durum | Kanıt | Yapılacak |
|---|---|---|---|---|
| 1 | macOS Apple Silicon temiz kurulum | READY | §2 | — |
| 2 | Başlangıç durumu ve test sınıflandırması | READY | 72/72; 327/32/0 | — |
| 3 | Lab 1–4 rehber komutları | READY | §3a | — |
| 4 | Rehber prompt'larıyla görevlerin çözülebilirliği | READY | §3b: 7/7 | Öğrenci anlamadan geçmesin diye "neden?" soruları zorunlu (M3) |
| 5 | Yerel kalite kapısı PASS/BLOCK | READY | §5 | — |
| 6 | Agent SDK mock ve canlı güvenlik katmanları | READY | §6 | — |
| 7 | Canlı inceleme gösterimi | CONDITIONAL | 2/3 başarı | Yedek rapor hazır; gösterimde kullanılabilir |
| 8 | "Sandbox kaçışı" canlı gösterimi | CONDITIONAL | Bugün yeniden üretilemedi | Canlı göstermeyin; testlerde modeli sabitleyin (öneri) |
| 9 | Claude Code MCP onay akışı | CONDITIONAL | Başsız bağlantı PASS; etkileşimli onay denenmedi | Preflight'ta katılımcı yapar |
| 10 | Secret taraması sınırları (bölünmüş/kodlanmış) | CONDITIONAL | §5 | Lab 4'te sınır olarak anlatılsın |
| 11 | GitHub Actions ve PR akışı | CONDITIONAL | Hiç çalışmadı | §7B adımları, eğitimden önce |
| 12 | Merge engelleme, zorunlu kontrol, insan onayı | **BLOCKED** (şu an) | Repo boş, ayar yok | `docs/github-setup.md` |
| 13 | CI'ın kötü niyetli PR'a karşı tek başına yeterliliği | **BLOCKED** | Sonuç sahteleme PASS aldı (S1); workflow PR'dan çalışır (S2) | CODEOWNERS (`/.github/`, `/tests/`, kapı dosyaları) + zorunlu onay. Sertleştirme önerisi onaya bağlı |
| 14 | Windows / WSL2 / Linux | CONDITIONAL | Denenmedi | Katılımcı platform envanteri; en az bir makinede prova |
| 15 | Intel Mac | **BLOCKED** | `cryptography` wheel yok | Başka makine |
| 16 | Fork PR onay lojistiği ve Actions süresi | CONDITIONAL | Ölçülmedi | Read rolü ya da onaya ayrılan süre; ilk koşuda süre ölçümü |

## 9. Sekiz başlıkta değerlendirme

| Başlık | Değerlendirme |
|---|---|
| **1. Teknik doğruluk** | Yüksek. Bütün rehber komutları birebir çalıştı (72/72); her lab'ın testleri beklenen biçimde kırmızıdan yeşile döndü; gün sonu all-pass. Bu aşamada iki test düzeneği hatası bulunup düzeltildi (canlı sonda assertion'ı ve rapordaki sayım). |
| **2. Güvenlik** | Katmanlar gerçek: hedef dalın kuralları, kurulumdan önce bağımlılık kapısı, filtrelenmiş agent çalışma kopyası, sıkı sandbox (macOS'ta canlı doğrulandı). Açık sınırlar dürüstçe belgelendi: sonuç sahteleme, workflow değişikliği, bölünmüş/kodlanmış secret. GitHub tarafındaki insan kontrolleri henüz yok. |
| **3. Öğretilebilirlik** | İyi: her oturum aynı OPS-201 iş kaydını kullanıyor ve her adımın bir kanıtı var. Risk: Claude Code görevleri saniyeler içinde çözüyor; öğrenme, açıklama ve tartışmaya bağlı. Testler matrisin anlamını tam doğrulamıyor (M4). |
| **4. Süreye uygunluk** | Lab 1–3 rahat. Lab 4 sıkışık ve GitHub tarafı ölçülmedi. Önerilen önlemler §4'te. |
| **5. Tek klasörden çalışabilirlik** | Doğrulandı: bütün gün tek klon, tek dal, tek sanal ortam. Prova ortamında başka bir repoya erişim yoktu. Eğitmen materyali çalışma zamanında gerekmiyor. |
| **6. Katılımcı ortam uyumluluğu** | Yalnızca macOS Apple Silicon doğrulandı. Diğer platformlar için garanti yok; Intel Mac engelli. |
| **7. GitHub ve ağ bağımlılıkları** | Eğitim günü ağ yalnızca Claude Code ve GitHub için gerekli. GitHub kurulumu (push, ayarlar, test hesabı) hiç yapılmadı ve eğitimin kritik yolunda. |
| **8. Maliyet** | Zorunlu öğrenci görevleri ücretli API çağrısı gerektirmiyor. Claude Code kullanımı katılımcı hesabından: provada 7 görev ~0,81 $ (Sonnet). Eğitmen canlı gösterimleri: inceleme 0,09–0,20 $. Claude Code tabanlı canlı testlerde model sabit değil; çalıştırma başına ~0,45 $ ölçüldü. |

## 10. Bu aşamanın canlı maliyeti

| Kalem | Ölçülen |
|---|---|
| Claude Code görev provası (7 görev, Sonnet 5.5) | 0,809 $ |
| Agent SDK: sondalar (3 koşu, Haiku) + 2 başarılı inceleme (Opus 5.5) | 0,294 $ |
| Claude Code sandbox kaçış testleri, son koşu (2 çalıştırma, `claude-opus-4-7[1m]`) | 0,894 $ |
| **Ölçülen toplam** | **≈ 2,00 $** |
| **Ölçülemeyen:** 6 Claude Code canlı test çalıştırması (geçici pytest klasörleri silindi) ve başarısız ilk inceleme | Çalıştırma başına sınır 0,50–0,75 $; **üst sınır 5,00 $**. Gözlenen birim maliyetle tahmin ~2,5–3 $ |

Toplam harcama, ölçülen 2 $ ile en fazla ~7 $ arasındadır. Ölçülemeyen kısım, canlı testlerin modeli sabitlememesinden ve maliyetin yalnızca geçici dosyaya yazılmasından kaynaklanıyor.

## 11. Onayınızı bekleyen öneriler (uygulanmadı)

1. **Sonuç sahteleme (S1):** Kalite kapısının bütünlük kontrolüne, PR'ın `tests/` altında eklediği satırlarda pytest eklenti ve hook işaretlerini (`pytest_plugins`, `hookimpl`, `pytest_runtest_`, `_pytest`) arayan bir kural eklemek. Sezgisel bir kontroldür ve atlatılabilir; asıl önlem CODEOWNERS'tır.
2. **Canlı testlerde model sabitleme:** `tests/live/claude_runner.py` ve MCP canlı testinde `--model` sabitlensin, kullanım ve maliyet `var/live-usage.jsonl`'e başarısız koşularda da yazılsın.
3. **CODEOWNERS'a `/tests/` eklensin:** `docs/github-setup.md`'deki öneriye.
4. **GitHub provası:** §7B'deki ilk push, ayarlar ve test PR'ları; ardından süre ölçümü.

## 12. Ek: Aşama 8 onayından sonra yapılanlar (2026-11-29)

| Konu | Yapılan | Kanıt |
|---|---|---|
| Sonuç sahteleme (S1) | `gate-integrity` içine sezgisel bir kontrol eklendi. Eklenmiş Python satırlarında şunları arar: `pytest_plugins`, `hookimpl`/`hookwrapper`/`hookspec`, `def pytest_*`, `_pytest`, `pluggy`, `PYTEST_ADDOPTS`/`PYTEST_PLUGINS`, `sys.modules` üzerinden `pytest` değiştirme. Bulgu, BLOCK + "eğitmen incelemesi gerekir" demektir. **Güvenlik garantisi değildir.** | 4 yeni test: eklenti/hook yakalanıyor; `_pytest` iç modülü yakalanıyor; **gizlenmiş erişim yakalanmıyor** (bilinen sınır, testle belgelendi); silinen satırlar işaretlenmiyor. PR A, B1, B2'de yanlış pozitif yok. |
| CODEOWNERS | `.github/CODEOWNERS` eklendi. Sahip: `@dogukanveziroglu`. Kapsam: `/.github/CODEOWNERS`, `/.github/workflows/`, `/ci/`, `/scripts/`, `/security/`, `/agent/`, `/tests/`, `/pyproject.toml`, `/requirements.txt` | Hesabın varlığı GitHub API ile doğrulandı. Repoda yazma yetkisi **doğrulanmadı** (kimlik doğrulaması gerekir). |
| Canlı testlerde model ve maliyet | Modeller sabitlendi (`tests/live/usage.py`). Her canlı çağrı, başarılı ya da başarısız, `var/live-usage.jsonl`'e yazılıyor. Bilinmeyen maliyet `unknown` olarak, bütçe üst sınırıyla birlikte kaydediliyor. Başarısız bir Agent SDK incelemesi artık kullanım bilgisini taşıyor. | 11 çevrimdışı test. Canlı doğrulama (1 çağrı): istenen ve raporlanan model `claude-sonnet-5-5`, maliyet 0,020 $ ölçüldü. |
| Public plan | `docs/implementation-plan.md` içindeki cevap niteliğindeki bölümler (OPS-201 kusurunun kodu, SQL injection kanıtı, matris karar taslağı) kavramsal anlatımla değiştirildi. Tam sürüm yalnızca eğitmen materyalinde. | Push öncesi denetim |
