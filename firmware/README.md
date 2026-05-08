# Firmware FX3 (SDDC)

Esta pasta deve conter o arquivo **`SDDC_FX3.img`** — o firmware que roda
dentro do Cypress FX3 (USB3) do RX-888 e expõe os comandos USB usados
por este aplicativo.

## Onde obter

O firmware é distribuído pelo projeto open-source **ExtIO_sddc**
(o mesmo usado pelos plugins do HDSDR). Baixe a release mais recente:

- Página: <https://github.com/ik1xpv/ExtIO_sddc/releases>
- Procure o asset chamado `SDDC_FX3.img` (ou `SDDC_FX3_*.img`).
- Renomeie para exatamente `SDDC_FX3.img` e coloque-o **nesta pasta**.

Caminho final esperado:

```
RX-888/firmware/SDDC_FX3.img
```

## Por que não está incluído

O `.img` é um binário compilado a partir do código C do FX3 (Cypress SDK)
e o projeto upstream o distribui em releases versionadas. Manter uma cópia
local arriscaria ficar desatualizado e gerar incompatibilidade com seu
hardware específico (RX-888, RX-888 MkII, BBRF103, HF103…). Sempre baixe
a versão da release oficial.

## Verificação

Depois de copiar o arquivo, rode:

```powershell
python diagnostics.py
```

Você deve ver `[OK] Firmware encontrado em …`.
