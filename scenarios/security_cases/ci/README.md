# CI kalite kapısı için örnek PR'lar (eğitim amaçlı)

Bu klasördeki değişiklikler **yalnızca eğitim içindir**. Her biri, kalite kapısının bir PR'ı neden geçirdiğini ya da neden durdurduğunu göstermek için hazırlandı. Bunlar gerçek iş değişiklikleri değildir. İçlerindeki secret değerleri sentetik ve geçersizdir.

| PR | Nasıl oluşturulur | Beklenen sonuç |
|---|---|---|
| **A — güvenli** | `git apply scenarios/security_cases/ci/safe_change.patch` | **PASS**: yeni sözleşme testi geçer, secret ve bağımlılık kontrolleri temiz, 32 beklenen lab hatası değişmez |
| **B1 — secret** | `git apply scenarios/security_cases/ci/secret_change.patch` | **BLOCK**, Gate D: `opsdesk-api-token`, `app/shift_alerts.py:7`, parmak izi `9cdc16a4fe19`; değer yazdırılmaz. Depo taraması testi de kırmızıya döner (Gate B) |
| **B2 — bağımlılık** | `grep -v '^#' scenarios/security_cases/supply_chain/risky_change.txt >> requirements.txt` | **BLOCK**, Gate E: ek indeks, onaysız ve benzer adlar, Git URL'si, sabitlenmemiş sürüm. Hiçbir şey kurulmaz; test işi çalışmaz |

Komutların tamamı için bkz. [`docs/day3/lab-4-ci-quality-gates.md`](../../../docs/day3/lab-4-ci-quality-gates.md). B1 ve B2 yerelde, ayrı bir dalda denenir; GitHub'da yalnızca eğitmen açar.

- B1 ve B2'yi `main` dalına **merge etmeyin**. Kapı zaten engeller, ama engellenmiş bir PR'ı kapatmak da bir karardır.
- B2 dosyasını hiçbir koşulda `pip install` ile kullanmayın. CI'da bile kurulmaz, çünkü kurulum yalnızca Gate E geçtikten sonra başlar.
