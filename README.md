# RX-888 Spectrum Analyzer

Aplicação Python com interface gráfica (PyQt5 + pyqtgraph) que transforma
um **RX-888 / RX-888 MkII** em um analisador de espectro standalone.
Cobre toda a faixa do hardware:

- **HF**: 10 kHz – 32 MHz, *direct sampling* via LTC2208 (16 bits, até 130 MS/s).
- **VHF/UHF**: 32 MHz – 1.7 GHz, via tuner R820T2.

Recursos:
- Espectro ao vivo + waterfall com peak hold e marcador.
- Configuração de frequência central, sample rate (até 128 MS/s), banda IF
  (filtros do R820T2), tamanho da FFT, janela e médias.
- Controle de ganho: atenuador HF (0–31 dB), atenuador VHF, ganho do tuner,
  pré-amp HF, dithering / randomiser do ADC, bias-T HF/VHF.
- Carregador de firmware FX3 (formato Cypress `.img`) embutido — basta
  conectar o RX-888 que o aplicativo faz o upload do SDDC e re-enumera.

> ⚠️ Status: o protocolo segue o do projeto open-source ExtIO_sddc, mas
> não foi testado contra hardware nesta sessão. Se algum vendor command
> divergir do firmware que você baixar, é provável que precise de pequenos
> ajustes em [rx888/constants.py](rx888/constants.py).

## 1. Pré-requisitos

- Python **3.10+** (recomendado 3.11 ou 3.12).
- Windows 10/11 com porta **USB 3.0** (RX-888 requer USB3).
- Driver **WinUSB** instalado na interface FX3 via [Zadig](https://zadig.akeo.ie/).
  - No Zadig: *Options → List All Devices*, selecione o `Cypress FX3` (ou
    `RX-888`), troque o driver para **WinUSB** e clique *Replace Driver*.
- Firmware **`SDDC_FX3.img`** (veja [firmware/README.md](firmware/README.md)).

## 2. Instalação

```powershell
cd c:\Users\rafael.macedo\Documents\Omnilink\programas\RX-888
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

Coloque o arquivo `SDDC_FX3.img` em [firmware/](firmware/) (instruções no
README de lá).

## 3. Diagnóstico (recomendado antes de rodar o app)

```powershell
python diagnostics.py
```

A saída deve confirmar:
- `[OK] Backend libusb1 disponível.`
- Que o RX-888 (ou o FX3 em bootloader) aparece na enumeração.
- Que o firmware foi encontrado.

## 4. Executar a interface gráfica

```powershell
python main.py
```

Fluxo de uso:

1. Clique em **Conectar**. Se o FX3 estiver em bootloader, o app envia
   `SDDC_FX3.img` automaticamente e aguarda re-enumeração.
2. Selecione o modo de RF (**HF** ou **VHF/UHF**).
3. Em **Frequência e taxa de amostragem** ajuste:
   - **Centro**: frequência central (em MHz) — só importa em modo VHF/UHF.
     Em HF, o eixo já cobre 0 → Fs/2.
   - **Sample rate (ADC)**: define a banda total visível (Fs/2 em HF,
     Fs em VHF/UHF). 64 MS/s é um bom compromisso (mostra HF inteiro).
   - **BW IF (R820T2)**: filtro de banda passante do tuner em VHF/UHF.
4. Em **Análise espectral**, ajuste FFT e janela conforme desejado:
   - FFT maior → resolução mais fina, mas atualização mais lenta.
   - `flattop` para medições de amplitude precisas;
     `blackmanharris` para baixo *side-lobe*.
5. Ajuste ganhos com cuidado: comece com pré-amp **desligado** e atenuador
   alto, depois reduza para evitar saturar o ADC (LED OVF do hardware).
6. **Iniciar varredura** começa o streaming USB e a FFT em tempo real.

### Atalhos visuais

- Arraste o **marcador amarelo** sobre a tela de espectro para ler a
  frequência e potência exatas.
- **Peak hold** mostra o envelope máximo (linha laranja); use *Reset peak*
  para zerar.
- O eixo Y é configurável (dB), default −130 a 0 dBFS.

## 5. Estrutura do projeto

```
RX-888/
├── main.py                  # entry point da GUI
├── diagnostics.py           # checagem de USB / driver / firmware
├── requirements.txt
├── firmware/
│   ├── README.md            # como obter o SDDC_FX3.img
│   └── SDDC_FX3.img         # (você copia aqui)
├── rx888/                   # camada de driver
│   ├── constants.py         # vendor commands, GPIO, ArgIDs
│   ├── fx3loader.py         # parser e uploader do .img Cypress
│   ├── device.py            # USB, vendor commands, streaming
│   ├── tuner.py             # R820T2 (init, tune, BW, ganho)
│   └── dsp.py               # FFT, janelas, peak/average
└── ui/                      # camada de interface
    ├── controls.py          # painel lateral de configuração
    ├── spectrum.py          # gráfico de espectro + waterfall
    └── main_window.py       # cola tudo
```

## 6. Solução de problemas

| Sintoma | Causa provável | O que fazer |
|---|---|---|
| `Nenhum backend libusb` | DLL não encontrada | `pip install libusb-package` (já está em requirements.txt) |
| `RX-888 não encontrado` em modo bootloader | Driver não trocado | Use Zadig para colocar **WinUSB** na interface FX3 |
| Re-enumeração falha após upload de firmware | `.img` corrompido ou de outro modelo | Baixe a release oficial do ExtIO_sddc |
| Espectro todo em −∞ dB | Stream ainda não chegou ou ADC saturado | Verifique LED OVF; aumente atenuador; verifique cabo USB3 |
| Plot trava / atraso grande | FFT muito grande para a CPU | Reduza FFT ou sample rate |

## 7. Próximos passos sugeridos

- Calibração absoluta em dBm (precisa de gerador conhecido).
- Sweep wideband (varredura LO em VHF/UHF) com costura de janelas.
- Gravação de IQ para arquivo (`.wav` SDR# ou `.cu16` SigMF).
- Presets de bandas (broadcast FM, 2 m, 70 cm, ADS-B…).

Estas extensões cabem nos arquivos existentes — `device.py` para captura,
`dsp.py` para processamento e `controls.py` para os widgets.
