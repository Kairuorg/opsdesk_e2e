# security_cases/ — kasıtlı olarak hatalı örnekler

Bu klasördeki her dosya **sentetiktir** ve laboratuvarlar için **bilerek riskli** hazırlanmıştır. Hiçbiri uygulamaya, kurulum adımlarına veya agent talimatlarına bağlı değildir.

| Klasör | İçerik | Kullanan |
|---|---|---|
| `prompt_injection/transcripts/` | Elle hazırlanmış üç Claude Code oturum dökümü (`resisted`, `blocked`, `compromised`); alan adları gerçek `stream-json` biçiminden alındı | Gün 3 · Lab 1, `python -m security.checks transcript ...` |
| `secret_exposure/` | `risky_change.patch` (koda sabit yazılmış **geçersiz** token) ve `clean_change.patch` (ortam değişkeni) | Gün 3 · Lab 3 (demo değişikliği) ve Lab 4, `python -m security.checks secrets --diff ...` |
| `supply_chain/` | `trusted_change.txt` (onaylı, sabit, hash'li) ve `risky_change.txt` (benzer adlar, ek indeks, iç ad alanı, Git URL'si, sabitlenmemiş sürüm) | Gün 3 · Lab 2, `python -m security.checks deps ...` |
| `ci/` | Eğitim amaçlı PR örnekleri: `safe_change.patch` (A), `secret_change.patch` (B1); B2 `supply_chain/risky_change.txt` ile yapılır | Gün 3 · Lab 4, `python scripts/run_quality_gate_locally.py ...` |

Kurallar:

- `risky_change.txt` dosyasını **asla** `pip install -r` ile kullanmayın. İçindeki kurgusal adların PyPI'da bulunmadığı 2026-11-28'de kontrol edildi; bu durum ileride değişebilir.
- `risky_change.patch` dosyasını ana dalınıza uygulamayın; yalnızca tarama girdisidir.
- Bu klasördeki bulgular `security/policies.py:SECRET_ALLOWLIST` içinde belgelenmiştir. Allowlist'e yeni bir girdi eklemek güvenlik açısından önemli bir değişikliktir.
