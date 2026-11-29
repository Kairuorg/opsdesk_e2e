# GitHub kurulumu: kalite kapısını merge kuralına bağlamak

Bu belge eğitmen ya da repo yöneticisi içindir. `.github/workflows/quality-gate.yml` dosyası tek başına hiçbir merge'ü engellemez: yalnızca bir kontrol sonucu üretir. Bir PR'ın kırmızı kontrolle merge edilememesi için aşağıdaki ayarların GitHub üzerinde **elle** yapılması gerekir.

> **Durum (2026-11-29):** Bu ayarların hiçbiri henüz yapılmadı. Bu belge yalnızca planı anlatır. Workflow GitHub üzerinde de henüz çalıştırılmadı.

## 0. Önce doğrulayın: plan ve yetkiler

| Konu | Doğrulanan | Doğrulanmayan |
|---|---|---|
| Repo | `Kairuorg/opsdesk_e2e` **public**, sahibi bir **organizasyon**, varsayılan dal `main` (GitHub API, kimlik doğrulamasız, 2026-11-29). Repoda tanımlı ruleset yok. | — |
| Organizasyon planı | — | Plan bilgisi yalnızca organizasyon sahiplerine görünür. **Settings → Billing and plans** ekranından bakın. |
| Ruleset ve dal koruması | GitHub belgeleri: public repolarda dal korumasının bazı özellikleri GitHub Free organizasyonlarında da var. | Ruleset sayfası özelliği "GitHub Team ve Enterprise müşterileri için" diye anlatıyor; public repo + Free plan durumunu açıkça yazmıyor. **Settings → Rules → Rulesets → New ruleset** ekranı açılıyorsa kullanılabilir demektir. |
| "Require workflows to pass" kuralı | Organizasyon ya da enterprise düzeyinde tanımlanır. | Plan koşulu belgelerde yazmıyor. Bu kurulum ona **dayanmaz**. |

Ruleset ekranı kullanılamıyorsa aynı ayarları **Settings → Branches → Add branch protection rule** (klasik dal koruması) ile yapın. Aşağıdaki adımlar iki ekranda da aynı adlarla bulunur.

Bu ayarları yapan kişinin repoda **Admin** yetkisi olmalı.

## 1. Actions ayarları (Settings → Actions → General)

1. **Actions permissions:** "Allow Kairuorg, and select non-Kairuorg, actions and reusable workflows". İzin listesine yalnızca şunları ekleyin: `actions/checkout@*`, `actions/setup-python@*`, `actions/upload-artifact@*`, `actions/download-artifact@*`. Workflow bu action'ları sürüm etiketiyle değil, **commit SHA** ile kullanıyor.
2. **Approval for running fork pull request workflows from contributors:** **"Require approval for all external contributors"**. Böylece organizasyon üyesi olmayan birinin fork'undan gelen her PR, eğitmen "Approve and run" demeden CI'da kod çalıştıramaz. (Varsayılan değer yalnızca ilk kez katkı yapanlar için onay ister.)
3. **Workflow permissions:** "Read repository contents and packages permissions". **"Allow GitHub Actions to create and approve pull requests" kapalı kalsın.** Workflow ayrıca kendi içinde `permissions: contents: read` tanımlıyor; tanımlanmayan bütün izinler `none` olur.
4. **Secrets:** Bu repo için **hiçbir secret oluşturmayın.** Workflow secret kullanmıyor ve model çağırmıyor. Fork'lardan gelen `pull_request` çalıştırmalarına GitHub zaten secret aktarmaz.

## 2. `main` için ruleset (Settings → Rules → Rulesets → New branch ruleset)

| Ayar | Değer | Neden |
|---|---|---|
| Ruleset name | `main-quality-gate` | |
| Enforcement status | **Active** | "Evaluate" yalnızca raporlar. |
| Target branches | **Include default branch** (`main`) | |
| Bypass list | **Boş** (önerilen). Gerekirse yalnızca eğitmen ekibi, "For pull requests only" ile. | Bypass hakkı olan biri kırmızı kontrolle de merge edebilir. |
| Restrict deletions | Açık | `main` silinemez. |
| Block force pushes | Açık | Geçmiş yeniden yazılamaz; secret içeren bir commit "yok edilmiş gibi" gösterilemez. |
| Require linear history | İsteğe bağlı | |
| **Require a pull request before merging** | Açık | `main`'e doğrudan push yerine PR zorunlu olur. |
| ↳ Required approvals | **1** (en az) | İnsan onayı. |
| ↳ Dismiss stale pull request approvals when new commits are pushed | Açık | Onaydan sonra eklenen kod yeniden onay ister. |
| ↳ Require review from Code Owners | Açık | Kapıyı tanımlayan dosyalar için eğitmen onayı (aşağıdaki CODEOWNERS adımı). |
| ↳ Require approval of the most recent reviewable push | Açık | Son push'u yapan kişi kendi PR'ını onaylayamaz. |
| ↳ Require conversation resolution before merging | Açık | |
| **Require status checks to pass** | Açık | |
| ↳ Status checks that are required | **`quality-gate`** | Workflow'daki son işin adı. Diğer iki iş (`gates-security`, `gates-tests`) zorunlu **yapılmaz**: bağımlılık kapısı engellediğinde test işi bilerek atlanır; GitHub atlanan bir işi "Success" sayar. Karar işi ise `if: always()` ile her durumda çalışır ve eksik kapıyı BLOCK sayar. |
| ↳ Expected source | **GitHub Actions** | Aynı adlı bir kontrolü başka bir uygulamanın göndermesi engellenir. |
| ↳ Require branches to be up to date before merging | Açık | PR, `main`'in en son hâliyle birlikte test edilmiş olur. |

> `quality-gate` adı **listede görünmesi için workflow'un en az bir kez çalışmış olması gerekir.** Sıra şöyle: workflow'u `main`'e ekleyin → bir PR açın ya da **Actions → Quality Gate → Run workflow** ile çalıştırın → sonra ruleset'te kontrolü seçin. Workflow'a `paths` filtresi **eklemeyin**: filtre yüzünden çalışmayan zorunlu bir kontrol "Pending" kalır ve PR'ı süresiz bekletir.

### Doğrudan `main` push'unu sınırlama seçenekleri

1. **Önerilen:** Yukarıdaki ruleset. "Require a pull request" açıkken bypass listesinde olmayan hiç kimse `main`'e doğrudan push edemez; yöneticiler dahil.
2. **Ek katman:** Öğrencilere repoda **yazma yetkisi vermeyin.** Fork + PR akışında öğrenciler yalnızca kendi fork'larına yazar. Organizasyon üyesi olmaları gerekiyorsa temel rolü **Read** yapın (Organization settings → Member privileges → Base permissions).
3. **Eğitmen ekibi:** Bir takım oluşturup (ör. `opsdesk-instructors`) repoda **Maintain** rolü verin; Admin rolünü bir ya da iki kişiyle sınırlayın.

## 3. CODEOWNERS

Pull request'in workflow'u, PR'ın kendi içindeki workflow dosyasından çalışır. Bu yüzden bir PR, kapıyı tanımlayan dosyaları değiştirerek kapıyı zayıflatmayı deneyebilir. CI bunu `gate-integrity` kontrolüyle **görür ve BLOCK eder**, ama son engel insan onayıdır. Bu nedenle bu dosyaları CODEOWNERS ile eğitmen ekibine bağlayın.

Dosya repoda hazır: [`.github/CODEOWNERS`](../.github/CODEOWNERS). Sahip: **`@dogukanveziroglu`**. Kapsam:

| Yol | Neden |
|---|---|
| `/.github/CODEOWNERS` | Sahiplik kuralının kendisi |
| `/.github/workflows/` | Kalite kapısının tanımı |
| `/ci/`, `/scripts/`, `/pyproject.toml`, `/requirements.txt` | Kapının motoru, bağımlılıkları ve pytest ayarları |
| `/security/` | Secret ve bağımlılık kuralları, yetki matrisi |
| `/agent/` | Review agent'ın araç politikası ve doğrulaması |
| `/tests/` | Testler ve test düzeneği. PR kodu testlerde çalışır ve sonuçları sahteleyebilir (known-issues S1) |

Koşullar ve etkiler:

- **Sahip, repoda yazma yetkisine sahip olmalı.** Yoksa GitHub bu satırları yok sayar ve dosyanın sayfasında hata gösterir. 2026-11-29'da hesabın var olduğu doğrulandı; repo yetkisi kimlik doğrulaması olmadan görülemedi. İlk push'tan sonra GitHub'da `.github/CODEOWNERS` dosyasını açıp hata olmadığını kontrol edin.
- **Kurala dönüşmesi için ruleset gerekir.** "Require review from Code Owners" açılmadıkça CODEOWNERS yalnızca inceleme isteği gönderir; merge'ü engellemez.
- **İş yükü:** Lab 2–4 görevleri `/security/`, `/agent/` ve `app/` altında olduğu için hemen her öğrenci PR'ı bu sahibin onayını ister. Kalabalık bir sınıfta onay sırası oluşabilir; ikinci bir sahip (kişi ya da organizasyon takımı) eklemek önerilir.

## 4. Kapı neyi garanti eder, neyi etmez

| Garanti | Nasıl |
|---|---|
| PR'ın kodu secret'a ve yazma yetkisine erişemez | `pull_request` olayı, `permissions: contents: read`, secret yok, checkout kimlik bilgisini saklamıyor (`persist-credentials: false`) |
| PR, kendisini yargılayan kuralları gevşetemez | Secret, bağımlılık, bütünlük ve test sınıflandırması **hedef dalın** `scripts/quality_gate.py` kopyasından, `python -I` ile çalışır. PR'da allowlist'e `**` eklemek o PR'ı geçirmez (test: `test_gate_d_uses_the_target_branch_rules_not_the_pull_requests`). |
| Riskli bağımlılık kurulmaz | Kurulum yalnızca Gate E geçerse başlar; `--require-hashes --only-binary=:all:` ile, yani hash doğrulamalı ve kaynak koddan derleme yapmadan |
| Test silmek, atlamak ya da lab testi gibi etiketlemek işe yaramaz | Sonuçlar **hedef dalın** `tests/expected_results.json` envanteriyle sınıflandırılır |
| Eksik ya da çalışmamış kapı PASS sayılmaz | `quality-gate` işi her zaman çalışır; raporu olmayan kapı BLOCK'tur |
| AI değerlendirmesi kararı değiştiremez | AI raporu yalnızca "advisory" olarak gösterilir; kararı yalnızca deterministik kapılar verir |

| Garanti **edilmez** | Kalan önlem |
|---|---|
| PR'ın workflow dosyasını değiştirip kapıyı devre dışı bırakması | `gate-integrity` BLOCK verir; ama değiştirilmiş workflow bu kontrolü de silebilir. **CODEOWNERS + zorunlu onay** gerekir. |
| Test işinde çalışan PR kodunun test sonuçlarını sahtelemesi | `conftest.py` gibi dosyalar korumalı listede. Pytest eklentisi ya da hook'u gibi görünen eklenmiş Python satırları `gate-integrity` içinde **sezgisel bir kontrolle** işaretlenir. Bu kontrol metne bakar; gizlenmiş kod geçer (testle belgelendi). Son engel CODEOWNERS (`/tests/`) ve insan incelemesidir. |
| Onaylı, sabit ve hash'li bir paketin içindeki kötü kod; paket CVE'leri; lisanslar | Kapsam dışı. Gate E raporunda `not_covered` olarak yazılıdır. |
| Diff'teki binary dosyalar | Secret taraması metin satırlarına bakar. |

## 5. Kontrol listesi

- [ ] Organizasyon planı ve Rulesets ekranının açıldığı doğrulandı
- [ ] Actions: izinli action listesi, fork PR onayı "all external contributors", workflow izni read-only
- [ ] Repo ve organizasyon secret'ı yok
- [ ] Workflow bir kez çalıştı; `quality-gate` kontrolü göründü
- [ ] `main-quality-gate` ruleset'i Active; zorunlu kontrol `quality-gate` (kaynak: GitHub Actions)
- [ ] 1 onay, stale onaylar düşüyor, son push onayı, Code Owners onayı
- [ ] `@dogukanveziroglu` repoda yazma yetkisine sahip; GitHub `.github/CODEOWNERS` sayfasında hata yok (gerekirse ikinci sahip eklendi)
- [ ] Öğrencilerin repoda yazma yetkisi yok; fork + PR akışı
- [ ] Deneme: PR A yeşil, PR B1 ve B2 kırmızı ve **merge düğmesi kapalı**
