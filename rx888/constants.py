"""Constants and enums for the RX-888 / SDDC firmware protocol.

Reference: ExtIO_sddc project (https://github.com/ik1xpv/ExtIO_sddc)
The FX3 firmware exposes vendor commands over USB endpoint 0.
"""
from enum import IntEnum

# USB identifiers
# Cypress FX3 in bootloader mode (no firmware loaded)
FX3_BOOTLOADER_VID = 0x04B4
FX3_BOOTLOADER_PIDS = (0x00F3, 0x00F0, 0x4720)

# RX-888 after SDDC firmware is loaded
RX888_VID = 0x04B4
RX888_PIDS = (0x00F1,)

# Bulk endpoint for IQ stream
BULK_IN_EP = 0x81

# ADC parameters
ADC_DEFAULT_RATE = 64_000_000   # 64 MHz default ADC clock
ADC_MAX_RATE = 130_000_000      # LTC2208 max sample rate
HF_MAX_FREQ = 32_000_000        # Above this we must use the R820T2 tuner


class FX3Cmd(IntEnum):
    """Vendor request codes accepted by the SDDC FX3 firmware."""
    STARTFX3   = 0xAA  # Start GPIF engine and stream samples to USB EP1
    STOPFX3    = 0xAB  # Stop GPIF engine
    TESTFX3    = 0xAC  # Read device info / sanity check
    GPIOFX3    = 0xAD  # Set GPIO bitmask on FX3
    I2CWFX3    = 0xAE  # Write to I2C bus (tuner, Si5351, etc.)
    I2CRFX3    = 0xAF  # Read from I2C bus
    RESETFX3   = 0xB1  # Reset FX3
    SETARGFX3  = 0xB6  # Set parameter (see ArgID)
    FREEMEM    = 0xB7
    SETDDC     = 0xB8  # Configure digital downconverter
    TUNERINIT  = 0xC0  # Initialise R820T2 tuner
    TUNERTUNE  = 0xC1  # Tune R820T2 to a given LO frequency (Hz)
    TUNERSTDBY = 0xC2  # Put R820T2 into standby


class GPIO(IntEnum):
    """GPIO bits driven by the FX3 firmware (combined into a 32-bit mask)."""
    DITH        = 1 << 0   # ADC dithering enable
    RANDO       = 1 << 1   # ADC randomiser enable
    LED_YELLOW  = 1 << 2
    LED_RED     = 1 << 3
    LED_BLUE    = 1 << 4
    ATT_SEL0    = 1 << 5   # HF step attenuator bit 0
    ATT_SEL1    = 1 << 6
    ATT_SEL2    = 1 << 7
    ADC_SHDWN   = 1 << 8   # ADC shutdown
    BIAS_HF     = 1 << 9   # Bias-tee on HF port
    BIAS_VHF    = 1 << 10  # Bias-tee on VHF port
    PGA_EN      = 1 << 11  # HF preamp (~9 dB)
    VHF_EN      = 1 << 12  # Switch antenna path to R820T2 (VHF/UHF mode)


class ArgID(IntEnum):
    """Parameter IDs for SETARGFX3."""
    R820_ATTENUATOR = 0x01
    R820_VGA        = 0x02
    R820_SIDEBAND   = 0x03
    R820_HARMONIC   = 0x04
    DAT31_ATT       = 0x10
    AD8340_VGA      = 0x11
    PRESELECTOR     = 0x12
    VHF_ATTENUATOR  = 0x13
    OVERLOAD        = 0x14
    ADC_FREQ        = 0x20
    TUNER_FREQ      = 0x21
    TUNER_BW        = 0x22
    TUNER_GAIN      = 0x23


class RFMode(IntEnum):
    NOT_RUN = 0
    HF      = 1   # Direct-sampling LTC2208, 0 - 32 MHz
    VHF     = 2   # R820T2 tuner path, 32 MHz - 1.7 GHz


# R820T2 reasonable LNA + Mixer + VGA gain steps in dB (lookup tables in firmware)
R820T2_LNA_GAIN_STEPS = [0, 9, 21, 29, 39, 45, 54, 56, 63, 65, 71, 72, 81, 90, 99, 105]
R820T2_VGA_GAIN_STEPS = list(range(0, 16))
