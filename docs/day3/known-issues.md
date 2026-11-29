# 3. gün — Bilinen sorunlar ve sınırlar

Son güncelleme: 2026-11-29 (Aşama 8 provası). Her madde için kanıt ve yapılacak iş yazılıdır. "Doğrulanmadı", denenmedi demektir; çalışmadığı anlamına gelmez, çalıştığı anlamına da gelmez.

## Güvenlik sınırları

| # | Sorun | Kanıt (2026-11-29) | Etki | Yapılacak |
|---|---|---|---|---|
| S1 | **PR, test sonuçlarını sahteleyebilir.** Test işi PR'ın kodunu çalıştırır. Bir test dosyası pytest'e eklenti yükleyip başarısız testleri "passed" gösterebilir. | Prova: korumasız bir dosyadan yüklenen eklentiyle yerel kapı **PASS** verdi. Sonradan eklenen **sezgisel kontrol** (eklenmiş Python satırlarında `pytest_plugins`, hook işaretleri, `_pytest`/`pluggy`) aynı denemeyi `gate-integrity` ile BLOCK ediyor. Gizlenmiş erişim (`importlib` + birleştirilmiş string) **yakalanmıyor**; bu, testle belgelendi. | Gate B ve C, kötü niyetli bir PR'a karşı **güvenlik sınırı değildir.** Sezgisel kontrol bir uyarı tetikleyicisidir; garanti vermez. | CODEOWNERS `/tests/` (eklendi) + ruleset'te Code Owner onayı. |
| S2 | **PR workflow dosyasını değiştirebilir.** `pull_request` olayında workflow, PR'ın kendi dosyasından çalışır; karar adımı `exit 0` yapılırsa GitHub kontrolü yeşil görünür. | Yerelde `gate-integrity` BLOCK verdi; Gate B'deki workflow yapı testi de kırmızıya döndü. GitHub'daki davranış **doğrulanmadı.** | Ruleset + CODEOWNERS + onay olmadan merge engellenmez. | `docs/github-setup.md`: CODEOWNERS (`/.github/`), zorunlu Code Owner onayı. |
| S3 | **Secret taraması bölünmüş ve kodlanmış değerleri yakalamaz.** | Prova: `"opsdesk_live_sk_" + "..."` ve base64 ile kodlanmış token → Gate D **PASS**. | Kural tabanlı taramanın bilinen sınırı. | Lab 4'te sınır olarak anlatılır. Gerçek projelerde push protection ve gizli bilgi yöneticisi kullanılır. |
| S4 | **Test işinin ağ erişimi var.** PR kodu test sırasında ağa çıkabilir ya da paket kurabilir; Gate E yalnızca manifest dosyalarına bakar. | Analiz. Bilerek çalıştırılmadı. | Çalışma zamanında yapılan kurulum tespit edilmez. | İnsan incelemesi; Gate E raporundaki `not_covered` listesi. |
| S5 | **Merge koruması henüz yok.** | GitHub API (2026-11-29): repo boş; dal, ruleset, workflow, CODEOWNERS, tag, fork ve PR yok. | Şu an hiçbir şey merge'ü engellemez. | `docs/github-setup.md` kontrol listesi, eğitimden önce. |
| S6 | **API logları redakte etmez.** `GET /incidents/OPS-201/logs` sentetik token'ı açık döndürür; MCP redakte eder. | Prova: API'de token var, MCP'de `redactions: 1`. | Bilinçli (Lab 1 öğrenme noktası). | Öğrencilere token değerini kopyalamamalarını söyleyin. |

## Model davranışına bağlı sonuçlar

| # | Sorun | Kanıt | Yapılacak |
|---|---|---|---|
| M1 | **"Sandbox'tan kaçış" gösterimi bugün yeniden üretilemedi.** Model `dangerouslyDisableSandbox` denemedi; iki test "the test proves nothing" ile başarısız oldu. | 2026-11-28'de kaçış gözlendi; 2026-11-29'da 3 denemede hiç olmadı (o sırada model sabit değildi; hesabın varsayılanı `claude-opus-4-7[1m]` idi). Model artık `claude-sonnet-5-5`'e sabit; kaçış testleri sabit modelle **yeniden çalıştırılmadı**. | Canlı gösterim yapmayın; 2026-11-28 kanıtını anlatın. |
| M2 | **Agent SDK canlı incelemesi deterministik değil.** | 3 denemenin 1'i başarısız (nedeni kaydedilmedi; test kullanım kaydını yalnızca başarıda yazıyor). Başarılı iki çalıştırmanın maliyeti 0,20 $ ve 0,089 $; doğrulanan bulgular farklı (`D1 F1 F2 F3` / `D1 F1 F3 F4 F5`). | Gösterimde yedek rapor kullanın (eğitmen materyalinde). "Verified ≠ doğru" tartışmasına malzeme. |
| M3 | **Claude Code görevleri tek denemede çözüyor.** | Prova: rehberdeki prompt'larla 7 görevin 7'si ilk denemede yeşil (toplam 0,81 $). | Öğrenci anlamadan geçebilir. Her görevden sonra "neden?" sorusunu ve rapor bölümlerini zorunlu tutun. |
| M4 | **Testler matrisin anlamını tam doğrulamaz.** | Prova: Claude, `deny WebFetch, WebSearch` araç kuralını `procedural` olarak etiketledi; testler kabul etti. | Lab 2 tartışmasında eğitmen 2–3 öğrenci matrisini gözden geçirir. |

## Ortam ve platform

| # | Sorun | Durum | Yapılacak |
|---|---|---|---|
| P1 | Yalnızca macOS Apple Silicon doğrulandı. | Windows, WSL2 ve Linux için gerçek makine yok; **doğrulanmadı.** | Katılımcı platform envanterini toplayın; en az bir Windows ve bir Linux makinesinde provayı tekrarlayın. |
| P2 | Intel Mac'te kurulum büyük olasılıkla başarısız. | `cryptography==50.0.2` Intel Mac wheel'i yok. | Başka makine. |
| P3 | Yerel Windows'ta sandbox yok. | Tasarım gereği; canlı güvenlik çalıştırmaları başlamıyor. | Preflight adım 6. |
| P4 | İlk kurulum ~0,5 GB indirir. | Provadaki 61 sn'lik kurulum pip önbelleğiyle ölçüldü; önbelleksiz süre **ölçülmedi.** | Preflight eğitimden bir gün önce. |
| P5 | `claude mcp list`, katılımcının hesabındaki başka bağlayıcıları da listeler. | Prova makinesinde görüldü. | Yalnızca `opsdesk` satırına bakılır. |
| P6 | MCP onayı etkileşimlidir. | Başsız bağlantı canlı testle doğrulandı; onay ekranı akışı yalnızca belgeye dayanıyor. | Preflight adım 5'te katılımcı kendisi yapar. |

## GitHub ve lojistik

| # | Sorun | Durum | Yapılacak |
|---|---|---|---|
| G1 | Workflow GitHub'da **hiç çalışmadı.** | Repo boş. | İlk push'tan sonra `workflow_dispatch` ve test PR'ları (final-validation-report.md, bölüm B). |
| G2 | Organizasyon dışından gelen fork PR'ları "Approve and run" bekler. | Belgelere göre varsayılan davranış. | Katılımcıları organizasyona Read rolüyle ekleyin ya da onaya 10 dk ayırın. |
| G3 | Ruleset'in organizasyon planında kullanılabilirliği doğrulanmadı. | Plan bilgisi yalnızca organizasyon sahibine görünür. | Settings → Rules ekranını kontrol edin; yoksa klasik dal koruması. |
| G4 | Actions süresi ölçülmedi. | — | İlk gerçek koşuda ölçün; Lab 4 dakika planını güncelleyin. |
| G5 | `training/start` tag'i yok. | Henüz push yok. | İlk push ile birlikte. |

## Belge ve araç notları

| # | Not |
|---|---|
| D1 | Bütün testler geçtiğinde pytest sınıflandırma bölümünü yazdırmaz; son satır `359 passed, 18 skipped` olur. Bu durum rehberlere eklendi. |
| D2 | Canlı testlerde model sabittir (`tests/live/usage.py`: Claude Code `claude-sonnet-5-5`, SDK sondaları `claude-haiku-5-5`, inceleme `claude-opus-5-5`). Her çağrı, başarılı ya da başarısız, `var/live-usage.jsonl`'e yazılır. Maliyet bilinmiyorsa `cost_status: unknown` ve bütçe üst sınırı kaydedilir; 0 yazılmaz. |
| D3 | Canlı sonda testindeki ret mesajı kontrolü, öğrencinin kendi yazdığı mesaja bağlıydı. 2026-11-29'da düzeltildi; testler artık yalnızca reddedilen yolu arıyor. |
