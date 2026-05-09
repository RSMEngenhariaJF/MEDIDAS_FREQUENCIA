# RX-888 Spectrum Analyzer

Aplicação Python com interface gráfica (PyQt5 + pyqtgraph) que transforma um
**RX-888 / RX-888 MkII** em um analisador de espectro standalone com
demodulador de FM broadcast integrado.

Faixas suportadas:

- **HF** — 10 kHz a ~32 MHz, amostragem direta via LTC2208 (16 bits, até 130 MS/s).
- **VHF/UHF** — 32 MHz a 1,7 GHz, via tuner R820T2.

## Recursos

| Categoria | Recurso |
|-----------|---------|
| Espectro | Linha ao vivo + waterfall colorido (viridis), peak hold, marcador arrastável |
| Áudio | Demodulador FM wideband/narrowband, saída para dispositivo de áudio padrão |
| Controle RF | Frequência central, sample rate (até 128 MS/s), banda IF do tuner |
| Ganhos | Atenuador HF (0/10/20 dB), atenuador VHF, ganho do tuner R820T2, pré-amp, dither/randomiser, bias-T HF/VHF |
| DSP | FFT configurável (512–65536 pts), 7 janelas, médias exponenciais |
| Usabilidade | Painel lateral rolável, banda sintonizada destacada em azul no espectro, status bar |
| Diagnóstico | `diagnostics.py` verifica USB, driver, firmware e stream antes da GUI |

---

## 1. Pré-requisitos

- **Python 3.10+** (testado com 3.11).
- **Windows 10/11** com porta USB 3.0 (o RX-888 requer USB3 para taxas acima de 32 MS/s).
- **Driver WinUSB** instalado na interface FX3 via [Zadig](https://zadig.akeo.ie/):
  *Options → List All Devices* → selecione `Cypress FX3` (ou `RX-888`) → troque para **WinUSB** → *Replace Driver*.
- Arquivo **`SDDC_FX3.img`** obtido a partir do projeto
  [ExtIO_sddc](https://github.com/ik1xpv/ExtIO_sddc/releases) (veja
  [firmware/README.md](firmware/README.md)).

---

## 2. Instalação

```powershell
# Clone ou baixe o repositório e entre na pasta
cd .\MEDIDAS_FREQUENCIA

# Crie e ative o ambiente virtual
python -m venv .venv
.\.venv\Scripts\Activate.ps1

# Instale as dependências
pip install -r requirements.txt

# Coloque o firmware em firmware\SDDC_FX3.img
```

**Dependências** (`requirements.txt`):

```
numpy>=1.24
scipy>=1.11
pyusb>=1.2.1
libusb-package>=1.0.26.2
PyQt5>=5.15
pyqtgraph>=0.13
sounddevice>=0.4
```

---

## 3. Diagnóstico rápido

Execute antes de abrir a GUI para confirmar que tudo está em ordem:

```powershell
python diagnostics.py
```

A saída deve confirmar:
- `[OK] Backend libusb1 disponível.`
- RX-888 ou FX3 bootloader detectado na enumeração USB.
- Firmware `SDDC_FX3.img` encontrado.

---

## 4. Executar a interface gráfica

```powershell
python main.py
```

### Fluxo de uso básico

1. **Conectar** — se o FX3 estiver em bootloader, o app envia o firmware
   automaticamente e aguarda re-enumeração (~3 s).
2. Selecione o modo de RF: **HF** ou **VHF/UHF**.
3. **Frequência e taxa de amostragem**:
   - *Centro* — frequência central em MHz (VHF/UHF); em HF o eixo cobre 0 → Fs/2.
   - *Sample rate* — define a banda total visível. 64 MS/s cobre todo o HF; use
     8–16 MS/s para visualizar canais VHF/UHF com resolução mais fina.
   - *BW IF* — filtro de IF do R820T2 (VHF/UHF).
4. **Análise espectral** — ajuste FFT, janela e número de médias:
   - FFT grande → maior resolução, atualização mais lenta.
   - `flattop` para medição de amplitude precisa; `blackmanharris` para baixo
     side-lobe.
5. **Ganhos** — comece com pré-amp desligado e atenuadores altos; reduza
   gradualmente para evitar saturação do ADC (LED OVF no hardware).
6. **Iniciar** — liga o streaming USB e a FFT em tempo real.

### Demodulador FM

O grupo **FM Áudio** aparece automaticamente em modo VHF/UHF:

| Controle | Descrição |
|----------|-----------|
| Áudio FM | Liga/desliga saída para o dispositivo de áudio padrão |
| Volume | 0 a 200 % |
| Mode | WFM (broadcast, 75 kHz / 15 kHz) ou NFM (narrow, 5 kHz / 4 kHz) |
| Desvio | Desvio de pico do FM discriminador (1–200 kHz) |
| Corte áudio | Frequência de corte LP do áudio (1–20 kHz) |
| Squelch | Limiar de potência IF; abaixo silencia o áudio (−100 a 0 dBFS) |
| De-ênfase | 75 µs (padrão americano/brasileiro), 50 µs (europeu) ou off |

> **Aliasing em taxas baixas** — ao usar 8 MS/s, a IF do R820T2 (4,57 MHz)
> fica acima do Nyquist (4 MHz) e alía para 3,43 MHz. O DSP e o eixo de
> frequências compensam isso automaticamente: o espectro e o áudio mostram
> sempre as frequências RF corretas.

### Atalhos visuais

- Arraste o **marcador amarelo** para ler frequência e potência exatas.
- **Peak hold** — envelope máximo em laranja; *Reset peak* para zerar.
- **Banda sintonizada** — região azul no espectro indica o canal demodulado.
- Eixo Y configurável; padrão −130 a 0 dBFS.
- Botão **Debug** imprime no terminal o estado do DSP e os 5 picos mais altos.

---

## 5. Estrutura do projeto

```
MEDIDAS_FREQUENCIA/
├── main.py                  # entry point da GUI
├── diagnostics.py           # checagem USB / driver / firmware
├── requirements.txt
├── firmware/
│   ├── README.md            # como obter o SDDC_FX3.img
│   └── SDDC_FX3.img         # (você coloca aqui, não versionado)
├── rx888/                   # camada de driver e DSP
│   ├── constants.py         # vendor commands, GPIO, ArgIDs
│   ├── fx3loader.py         # parser/uploader de .img Cypress
│   ├── device.py            # USB, vendor commands, streaming
│   ├── tuner.py             # R820T2 (init, tune, BW, ganho)
│   ├── dsp.py               # FFT, janelas, médias, calibração de eixo
│   └── fm_demod.py          # demodulador FM (NCO, discriminador, áudio)
└── ui/                      # camada de interface PyQt5
    ├── controls.py          # painel lateral rolável
    ├── spectrum.py          # espectro + waterfall + marcador
    └── main_window.py       # cola todos os módulos
```

---

## 6. Solução de problemas

| Sintoma | Causa provável | Solução |
|---------|----------------|---------|
| `Nenhum backend libusb` | DLL ausente | `pip install libusb-package` |
| `RX-888 não encontrado` | Driver incorreto | Zadig → **WinUSB** na interface FX3 |
| Re-enumeração falha após firmware | `.img` corrompido ou de modelo errado | Baixe a release oficial do ExtIO_sddc |
| Espectro todo em −∞ dB | Stream não iniciou ou ADC saturado | Verifique LED OVF; aumente atenuador; use cabo USB3 |
| Plot trava / lag grande | FFT muito pesada | Reduza FFT size ou sample rate |
| Áudio com ruído excessivo | Squelch desativado ou limiar alto | Abaixe o squelch (ex.: −50 dBFS) |
| Sinal aparece na frequência errada em 8 MS/s | (já corrigido) | Atualizado automaticamente pelo DSP |
| `sounddevice` não instalado | Pacote ausente | `pip install sounddevice`; FM fica desabilitado sem ele |

---

## 7. Notas de implementação

### Correção de aliasing de IF

Ao usar taxas de ADC onde `IF > Fs/2` (ex.: 8 MS/s, IF = 4,57 MHz):

```
eff_if = Fs - IF   # quando IF > Nyquist
freqs  = raw_freqs - eff_if + center_freq
```

O mesmo folding é aplicado no eixo x do plot e na NCO do demodulador FM,
garantindo que espectro e áudio sejam consistentes em qualquer taxa.

### NCO do demodulador FM

Usa `np.cumprod(complex64)` em vez de `np.exp(float64)`:

```python
rot = np.complex64(np.exp(1j * dphi))
nco = np.cumprod(np.full(n, rot, dtype=np.complex64)) / rot
```

Reduz o tempo de processamento em ~15× para blocos grandes (necessário em
64 MS/s onde um bloco USB tem 131 072 amostras e chega a cada ~2 ms).

---

## 8. Próximos passos sugeridos

- Calibração absoluta em dBm (requer gerador de referência).
- Sweep wideband em VHF/UHF com costura de janelas de frequência.
- Gravação de IQ para arquivo (`.wav` SDR# ou `.cu16` SigMF).
- Presets de bandas (broadcast FM, 2 m amateur, 70 cm, ADS-B 1090 MHz…).
- RDS decoder sobre o canal de FM demodulado.

---

## Licença

Veja [LICENSE](LICENSE).
