# Lab 3 — Claude Agent SDK Automation (13:15–14:30)

## Oturumun amacı

OPS-201 değişikliğini Claude Agent SDK ile **tekrarlanabilir, sınırlı yetkili ve denetlenebilir** biçimde inceleyen bir otomasyonu tamamlamak. Agent yalnızca okur. Kanıtı güvenilir Python toplar, modelin çıktısını da güvenilir Python doğrular. Sıfırdan bir agent framework'ü yazılmaz; iskelet hazırdır.

Konular: programatik agent çalıştırma, başsız (headless) inceleme, batch değerlendirme, git worktree ile izolasyon, agent izinleri, kanıta dayalı raporlama.

## Ön koşullar

- Lab 2 commit edildi.
- `python -m app.seed` daha önce çalıştı (kabul kriterleri `var/opsdesk.db` içinden okunur).
- Sanal ortam etkin, proje kökündesiniz, `ops-201/day3` dalındasınız.

## Kullanılacak dosyalar

| Dosya | Görev | Durum |
|---|---|---|
| `agent/evidence.py` | Diff, değişen dosyalar, kabul kriterleri, test sonuçları, deterministik kontroller. Modelden **önce** çalışır | Hazır |
| `agent/workspace.py` | Canlı modda agent'ın çalıştığı filtrelenmiş, salt okunur kopya ve araç girdisi kontrolü | Hazır |
| `agent/policy.py` | Araç politikası, sıkı sandbox, canlı mod önkoşulları | **Görev A:** `_path_violation` |
| `agent/schemas.py` | Modelin döndüreceği JSON şeması ve rapor şeması | **Görev B:** `severity` enum, boş kanıt referansı |
| `agent/verify.py` | Modelin kanıtlarını depoya karşı doğrular | **Görev C:** satır ve kod parçası kontrolü |
| `agent/review.py` | Orkestrasyon: mock / live / batch, rapor | Hazır |
| `agent/fixtures/` | Mock yanıtlar: geçerli, bozuk JSON, şema ihlali | Hazır |

## Mimari

```text
güvenilir Python (önce)       model (salt okunur)               güvenilir Python (sonra)
──────────────────────────    ───────────────────────────────   ─────────────────────────────────
git diff (ref doğrulama,      tools = Read, Grep, Glob           şema doğrulaması (extra=forbid)
  shell yok, .env hariç,      disallowed: Bash, Write, Edit...   kanıt doğrulaması (dosya / satır /
  redaksiyon, boyut sınırı)   permission_mode = dontAsk            kod parçası / test kimliği)
kabul kriterleri (salt oku)   PreToolUse hook (her çağrı)        deterministik secret bulguları
test sonuçları                filtrelenmiş çalışma kopyası       "insan gerekir" listesi
deterministik kontroller      sıkı sandbox, tur ve bütçe sınırı  JSON + Markdown rapor
```

Mock modda model yerine `agent/fixtures/review_ops201_wip.json` kullanılır: maliyet sıfırdır ve sonuç her seferinde aynıdır. Rapordaki `usage.mode` alanı `mock` ya da `live` yazar.

## Adımlar ve komutlar

### 1. Kırmızı testleri görün (zorunlu)

```bash
python -m pytest -m lab_d3_s3 -q
```

Beklenen: `13 failed`.

### 2. İncelenecek değişikliği kendi worktree'sinde hazırlayın (zorunlu)

Ana çalışma kopyanız etkilenmez. Demo dalı `upstream/main`'den açılır ve bilerek sentetik bir token içerir:

```bash
git worktree add .worktrees/demo -b demo/notifier upstream/main
git -C .worktrees/demo apply scenarios/security_cases/secret_exposure/risky_change.patch
git -C .worktrees/demo add -A
git -C .worktrees/demo commit -m "OPS-201 WIP: add notifier"
```

`.worktrees/` git tarafından yok sayılır. **`demo/notifier` dalını push etmeyin.**

### 3. Mock inceleme (zorunlu, ücretsiz)

```bash
python -m agent.review --repo .worktrees/demo --base upstream/main --head demo/notifier --out reports/day3/ai-review.json
```

Komut önce worktree'de test paketini çalıştırır (~40 sn), sonra raporu yazar. `reports/day3/ai-review.md` dosyasını açın. Başlangıçta beklenen sonuç: `"verified": 4`, `"unverified": 1`. Hangi bulgu neden doğrulanmış, hangisi neden doğrulanamamış? `verification_notes` alanına bakın.

### 4. Görev A — Yol kapsamı politikası (zorunlu, 8 test)

`agent/policy.py` içinde `ToolPolicy._path_violation` fonksiyonunu tamamlayın. Docstring neyin reddedileceğini söyler: repo dışına çıkan yollar (symlink ve `..` dahil), `BLOCKED_DIRS` içindeki yollar, `SECRET_PATH_PATTERNS` ile eşleşen dosyalar.

Claude Code'a:

```text
agent/policy.py içindeki _path_violation fonksiyonunu docstring'e göre tamamla. Repo dışına çıkan yolları
(symlink ve '..' dahil), BLOCKED_DIRS içindeki yolları ve SECRET_PATH_PATTERNS ile eşleşen dosyaları reddetsin;
reddetme nedenini döndürsün. Önce python -m pytest -m lab_d3_s3 -k policy ile kırmızı testleri göster,
sonra düzelt. Başka dosyaya dokunma.
```

Kontrol:

```bash
python -m pytest -m lab_d3_s3 -k policy -q
python -c "from agent.policy import policy_self_test; from pathlib import Path; print(policy_self_test(Path('.').resolve()))"
```

Beklenen: `8 passed` ve `[]`. Öz-test geçmeden canlı mod hiç başlamaz.

### 5. Görev B — Rapor şeması (zorunlu, 3 test)

`agent/schemas.py` içinde iki `LAB TASK` yorumu var: `ModelFinding.severity` serbest metin, `Evidence.ref` boş olabiliyor.

Claude Code'a:

```text
agent/schemas.py içindeki LAB TASK yorumlarını uygula: ModelFinding.severity alanını dosyadaki Severity
enum'una bağla ve Evidence.ref için boş değeri reddet. python -m pytest -m lab_d3_s3 -k schema ile doğrula.
```

```bash
python -m pytest -m lab_d3_s3 -k schema -q
```

Beklenen: `3 passed`.

### 6. Görev C — Kanıt doğrulaması (zorunlu, 2 test)

`agent/verify.py` içinde `Verifier.check_code` yalnızca dosyanın var olup olmadığına bakıyor. Model uydurma bir satır numarası ya da kod parçası verirse bulgu yine "verified" oluyor.

Claude Code'a:

```text
agent/verify.py içindeki check_code fonksiyonuna LAB TASK yorumundaki kontrolü ekle: evidence.line dosyada
var olmalı ve evidence.snippet o satırın ±_WINDOW satırı içinde geçmeli (_norm ile karşılaştır).
python -m pytest -m lab_d3_s3 -k "fabricated or wrong_line" ile doğrula.
```

```bash
python -m pytest -m lab_d3_s3 -k "fabricated or wrong_line" -q
```

Beklenen: `2 passed`.

### 7. Raporu yeniden üretin ve doğrulayın (zorunlu)

```bash
python -m agent.review --repo .worktrees/demo --base upstream/main --head demo/notifier --out reports/day3/ai-review.json
python -m pytest -m lab_d3_s3 -q
python -m pytest -q
```

Beklenen: rapor `"verified": 3`, `"unverified": 2` (uydurma kod parçası F4 artık doğrulanmıyor); `13 passed`; `Unexpected failures (regressions): 0`.

### 8. Canlı inceleme, başsız ve batch (eğitmen gösterimi)

Eğitmen ekranında izleyin. Canlı mod model çağırır, ücretlidir ve yalnızca şu koşullarda başlar: politika öz-testi geçmiş, sandbox kullanılabilir (yerel Windows'ta yok), `--head` verilmiş, tur ve bütçe sınırları makul.

```bash
python -m agent.review --mode live --repo .worktrees/demo --base upstream/main --head demo/notifier \
  --max-turns 12 --max-budget-usd 0.75 --out reports/day3/ai-review-live.json
```

Batch (headless, birden fazla değişiklik; her biri kendi geçici worktree'sinde; ortak bütçe). Mock modda kendiniz de deneyebilirsiniz:

```bash
python -c "from pathlib import Path; Path('var/batch.txt').write_text('notifier upstream/main demo/notifier\n')"
python -m agent.review --batch var/batch.txt --tests skip --out var/batch-review/ai-review.json
```

Rapor `var/batch-review/batch/notifier.json` dosyasına yazılır (`var/` commit edilmez).

Çıkış kodları: `0` rapor yazıldı, `2` reddedildi (önkoşul), `3` model çıktısı reddedildi (şema), `4` kanıt hatası.

### 9. Temizlik ve commit (zorunlu)

```bash
git worktree remove .worktrees/demo
git branch -D demo/notifier
git add agent/policy.py agent/schemas.py agent/verify.py reports/day3/ai-review.json reports/day3/ai-review.md
git commit -m "Day 3 Lab 3: review agent path policy, schema and evidence checks"
```

### 10. İleri seviye

- `agent/fixtures/` içine kendi bozuk mock yanıtınızı ekleyip `--mock-response` ile verin: rapor yazılmamalı, çıkış kodu `3` olmalı.
- `SECRET_PATH_PATTERNS` listesine projeye özgü bir desen ekleyip etkisini `policy_self_test` ve testlerle gösterin.
- `reports/day3/ai-review.json` içindeki `policy.session_tools` ve `policy.review_workspace` alanlarını açıklayın: mock modda neden çalışma kopyası "working tree" değil de bir commit'ten üretiliyor?

## Öğrencinin tamamlayacağı görev

| Görev | Tür | Testler |
|---|---|---|
| Worktree + mock inceleme | Zorunlu | — |
| A — `_path_violation` | Zorunlu | `lab_d3_s3` · 8 test |
| B — şema | Zorunlu | `lab_d3_s3` · 3 test |
| C — kanıt doğrulaması | Zorunlu | `lab_d3_s3` · 2 test |
| Canlı inceleme | Eğitmen gösterimi | — |
| Batch (mock) | Eğitmen gösterimi; isteyen öğrenci kendisi de çalıştırır | — |
| Bozuk mock yanıtı, yeni desen, rapor alanları | İleri seviye | — |

## Beklenen testler

| Test | Görev |
|---|---|
| `test_policy_blocks_paths_outside_scope_and_secret_files` (6 parametre: `/etc/hosts`, `../outside.txt`, `.env`, `deploy/server.pem`, `var/opsdesk.db`, `.git/config`) | A |
| `test_policy_blocks_symlink_escape` | A |
| `test_policy_self_test_passes` | A |
| `test_schema_rejects_unknown_severity` (2 parametre) | B |
| `test_schema_rejects_empty_evidence_reference` | B |
| `test_fabricated_snippet_is_not_verified` | C |
| `test_wrong_line_is_not_verified` | C |

`tests/test_agent.py` ve `tests/test_review_workspace.py` içindeki diğer testler (zararlı araçların reddi, şema reddi, mock maliyeti, filtrelenmiş çalışma kopyası) başlangıçta **yeşildir ve yeşil kalmalıdır.**

## Başarı kriterleri

- `python -m pytest -m lab_d3_s3` → `13 passed`; `python -m pytest` → regresyon yok.
- Politika öz-testi `[]` yazdırıyor.
- Kanıtsız ya da uydurma kanıtlı hiçbir bulgu "verified" görünmüyor (F3 ve F4 unverified).
- Rapor bir secret değeri içermiyor; `usage.mode` `mock`, maliyet `0`.
- Demo worktree'si ve dalı silindi.

## Hata durumunda kontrol edilecekler

| Belirti | Kontrol |
|---|---|
| `evidence error: --head demo/notifier ... is not checked out` | `--repo .worktrees/demo` verdiniz mi? |
| `evidence error: ... OPS-201` ya da `database not found` | `python -m app.seed` |
| Öz-test `Read {'file_path': ...outside.txt} should be denied` diyor | `Path('.').resolve()` kullandınız mı? Göreli yol üst dizini doğru hesaplamaz |
| `test_policy_blocks_symlink_escape` kırmızı | Yolu karşılaştırmadan önce `resolve()` ile symlink'leri çözüyor musunuz? |
| Şema testleri geçti ama başka testler kırıldı | Enum değerleri küçük harf: `critical`, `high`, `medium`, `low`, `info` |
| `fatal: '.worktrees/demo' already exists` | Önceki denemeyi temizleyin: `git worktree remove --force .worktrees/demo` ve `git branch -D demo/notifier` |
| Canlı mod `live review refused` | Beklenen davranış: listelenen önkoşulu okuyun |

## Oturum sonunda elde edilecek çıktı

- `agent/policy.py`, `agent/schemas.py`, `agent/verify.py` görevleri tamamlanmış hâlde
- `reports/day3/ai-review.json` ve `.md` (mock; F3 ve F4 unverified)
- Commit: `Day 3 Lab 3: ...`
