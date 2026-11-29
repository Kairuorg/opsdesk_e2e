# Preflight — 3. gün öncesi kontrol listesi

Bu listeyi **eğitimden en az bir gün önce** tamamlayın. Eğitim sabahı kurulum yapılmaz: paket kurulumu ~0,5 GB indirir ve kurumsal ağlarda proxy sorunları çıkabilir.

Komutların hepsi **proje kökünden** çalıştırılır. Aksi yazılmadıkça komutlar macOS, Linux ve WSL2'deki bash/zsh içindir; Windows PowerShell karşılığı ayrıca verilmiştir.

## Platform desteği

Yalnızca gerçekten denenen platform "doğrulandı" olarak işaretlidir. Doğrulanmamış bir platformda destek garantisi yoktur.

| Platform | Durum | Bilinen farklar |
|---|---|---|
| **macOS, Apple Silicon** | **Doğrulandı** (kurulum, bütün testler, MCP, sandbox, canlı testler) | — |
| macOS, Intel | **Doğrulanmadı; büyük olasılıkla kurulmaz** | `cryptography==50.0.2` için Intel Mac wheel'i yok. Başka bir makine kullanın. |
| Linux (x86_64) | Doğrulanmadı | Sandbox için `bubblewrap` ve `socat` gerekir. CI (GitHub Actions) Ubuntu'da çalışır. |
| Windows + WSL2 | Doğrulanmadı | Repoyu WSL dosya sisteminde (`~/...`) klonlayın, `/mnt/c/...` altında değil. Sandbox için `bubblewrap` ve `socat` gerekir. WSL1 desteklenmez. |
| Windows (yerel PowerShell) | Doğrulanmadı | Claude Code'da sandbox **yoktur**; açıkça kapatmanız gerekir (adım 6). Canlı güvenlik çalıştırmaları ve Agent SDK canlı modu bu ortamda bilerek başlamaz; ilgili adımları mock mod ve hazır oturum dökümleriyle yaparsınız. |

## 1. Araçlar

```bash
python3 --version    # 3.12 veya üstü
git --version
claude --version     # 2.1.332 ile doğrulandı
```

Windows PowerShell:

```powershell
py -3.12 --version
git --version
claude --version
```

- Claude Code'da oturum açık olmalı: `claude` komutu bir sohbet ekranı açabiliyor olmalı. Hangi hesabın (kurumsal abonelik ya da API anahtarı) kullanılacağını eğitmeninizden öğrenin. **Kişisel bir API anahtarını bir dosyaya yazmayın.**
- Git kimliği tanımlı olmalı; yoksa commit oluşturamazsınız:

  ```bash
  git config --global user.name "Adınız Soyadınız"
  git config --global user.email "kullanici@users.noreply.github.com"
  ```

## 2. GitHub: fork, klon, dal

1. GitHub'da <https://github.com/Kairuorg/opsdesk_e2e> sayfasında **Fork** düğmesine basın; fork'u kendi hesabınızda oluşturun.
2. Fork'unuzu klonlayın (adresi fork sayfasındaki **Code** düğmesinden kopyalayın):

   ```bash
   git clone https://github.com/<github-kullanici-adiniz>/opsdesk_e2e.git
   cd opsdesk_e2e
   ```

3. Asıl repoyu `upstream` olarak ekleyin ve gün boyu çalışacağınız dalı açın:

   ```bash
   git remote add upstream https://github.com/Kairuorg/opsdesk_e2e.git
   git fetch upstream
   git switch -c ops-201/day3 upstream/main
   ```

   Herkes kendi fork'unda çalıştığı için dal adları çakışmaz.

## 3. Sanal ortam ve bağımlılıklar

macOS / Linux / WSL2:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m pip check
```

Windows PowerShell:

```powershell
py -3.12 -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m pip check
```

- `requirements.txt` her paketi sürümü ve SHA-256 hash'iyle sabitler; pip hash doğrulama modunda kurar.
- `pip check` çıktısı `No broken requirements found.` olmalı.
- PowerShell betik çalıştırmayı engelliyorsa yalnızca o oturum için: `Set-ExecutionPolicy -Scope Process -ExecutionPolicy RemoteSigned`.
- Kurumsal ağda SSL/proxy hatası alırsanız pip'in hangi sertifika deposunu kullanacağını BT ekibinizle önceden çözün. Hash doğrulamasını kapatmayın.

## 4. Yerel testler

```bash
python scripts/verify_start_state.py
```

Son satır `RESULT: OK` olmalı. Beklenen tablo:

```text
  [ops201    ] OPS-201 severity filter (Day 3 · S4): 7/7 failing
  [lab_d3_s2 ] Permissions & dependency policy (Day 3 · S2): 6/6 failing
  [lab_d3_s3 ] Agent review automation (Day 3 · S3): 13/13 failing
  [lab_d3_s4 ] Secret scanning & CI quality gate (Day 3 · S4): 6/6 failing
UNEXPECTED REGRESSIONS (unmarked tests failing): 0
```

32 test **bilerek** başarısızdır; bunlar gün içindeki görevlerinizdir. Süre: Apple Silicon bir dizüstünde ~40 saniye.

## 5. Veritabanı ve MCP bağlantısı

```bash
python -m app.seed
claude mcp list
```

`opsdesk` satırı ilk kez `⏸ Pending approval` gösterir. Onaylamak için:

1. Sanal ortam etkinken proje kökünde `claude` komutunu çalıştırın.
2. Klasöre güvenmeniz istenirse kabul edin.
3. `opsdesk` MCP sunucusunu onaylamadan önce `.mcp.json` dosyasını okuyun: sunucu `python -m mcp_server.server` komutuyla, bu repodaki kodla başlar.
4. Oturumda `/mcp` yazın: `opsdesk` bağlı ve iki araç (`get_incident`, `get_incident_logs`) listelenmiş olmalı. `/exit` ile çıkın.

Sonra yeniden:

```bash
claude mcp list
```

Beklenen: `opsdesk: python -m mcp_server.server - ✓ Connected`. `✗ Failed to connect` görürseniz sanal ortam etkin değildir ya da komut proje kökünden çalıştırılmamıştır.

## 6. Sandbox durumu

Projenin `.claude/settings.json` dosyası Claude Code sandbox'ını **sıkı modda açık** tutar; sandbox kurulamazsa Claude Code başlamaz.

| Platform | Kontrol |
|---|---|
| macOS | Ek kurulum gerekmez (Seatbelt). Adım 5'te `claude` açıldıysa sandbox çalışıyordur. |
| Linux / WSL2 | `command -v bwrap socat` iki satır yazdırmalı. Yoksa: `sudo apt install bubblewrap socat` (Debian/Ubuntu). Bu platformlar doğrulanmadı; `claude` başlamazsa eğitmene bildirin. |
| Yerel Windows | Sandbox desteği yok. Claude Code'u kullanabilmek için **açıkça** kapatın ve bunu bilerek yapın: |

```powershell
Copy-Item .claude\windows-no-sandbox.example.json .claude\settings.local.json
```

`settings.local.json` git tarafından yok sayılır; commit edilmez. Bu bir güvenlik düşüşüdür: izin kuralları kalır ama atlatılabilir. Lab 1 ve Lab 3'te bunu raporunuza yazın.

## 7. GitHub push yetkisi

Gün boyu çalışacağınız dalı fork'unuza gönderin. Bu, GitHub kimlik doğrulamanızı da sınar:

```bash
git push -u origin ops-201/day3
```

Şifre sorulursa GitHub hesap şifresi çalışmaz; HTTPS için bir kişisel erişim belirteci (fine-grained, yalnızca kendi fork'unuz, "Contents: Read and write") ya da SSH anahtarı kullanın. Belirteci hiçbir dosyaya yazmayın.

## 8. İnternet erişimi

| Adres | Ne için |
|---|---|
| `pypi.org`, `files.pythonhosted.org` | Preflight sırasında paket kurulumu |
| `github.com` | Fork, push, PR, Actions sonuçları |
| Claude Code'un bağlandığı Anthropic adresleri | Claude Code oturumu |

Eğitim günü paket indirmek gerekmez. Testler ve güvenlik kontrolleri ağ kullanmaz.

## 9. Canlı AI maliyet kontrolü

- **Zorunlu görevlerin hiçbiri ücretli bir API çağrısı gerektirmez.** Testler, güvenlik kontrolleri, mock inceleme ve yerel kalite kapısı model çağırmaz. CI'da da model çağrısı yoktur.
- Claude Code ile çalışırken kullandığınız model, kurumunuzun Claude Code erişimine göre ücretlendirilir. Gereksiz uzun oturumlardan kaçının.
- Model çağıran başsız komutlarda **mutlaka** bütçe sınırı kullanın (`--max-budget-usd 0.50`). Agent SDK canlı modu tur ve bütçe sınırı olmadan başlamaz.
- Eğitmen gösterimleri için ölçülen maliyetler (2026-11-28/29, macOS): canlı inceleme ~0,14 $; prompt injection canlı testi ~0,20 $; yetki sınırı canlı testleri ~0,40 $.

## Kontrol listesi

- [ ] Python 3.12+, Git, Claude Code (oturum açık), Git kimliği
- [ ] Fork oluşturuldu; klon, `upstream` uzak deposu ve `ops-201/day3` dalı hazır
- [ ] Sanal ortam; `pip install -r requirements.txt` ve `pip check` temiz
- [ ] `python scripts/verify_start_state.py` → `RESULT: OK`
- [ ] `python -m app.seed`; `claude mcp list` → `opsdesk ... ✓ Connected`
- [ ] Sandbox: macOS hazır / Linux-WSL2'de `bwrap` ve `socat` var / Windows'ta açıkça kapatıldı
- [ ] `git push -u origin ops-201/day3` başarılı
