"""SQU-6: MK1/MK2 SPH0645LM4H-B (obsolete) -> TDK ICS-43434. One-shot, run from the repo root.

Same pad geometry and pin numbering (1 WS, 2 LR/SEL, 3 GND, 4 SCK/BCLK, 5 VDD, 6 SD/DATA) and the
stock symbols have identical pin positions, so only lib_id and properties change. Nets must not move:
diff tools/sch_nets.py output before/after.
"""
import re, sys
sys.path.insert(0, 'tools')
from sch_edit import Sheet, _block

OLD, NEW = 'Sensor_Audio:SPH0645LM4H', 'Sensor_Audio:ICS-43434'
sh = Sheet('hw/neural-node/microphone.kicad_sch')
sh._lib(NEW)
assert sh.text.count(f'(lib_id "{OLD}")') == 2
sh.text = sh.text.replace(f'(lib_id "{OLD}")', f'(lib_id "{NEW}")')

# Drop the now-unused SPH0645 definition from lib_symbols.
i = sh.text.index(f'\t\t(symbol "{OLD}"')
blk = _block(sh.text, i + 2)
sh.text = sh.text[:i - 1] + sh.text[i + 2 + len(blk):]

for ref in ('MK1', 'MK2'):
    sh.set_props(ref,
                 Value='ICS-43434',
                 Footprint='Sensor_Audio:InvenSense_ICS-43434-6_3.5x2.65mm',
                 Datasheet='https://invensense.tdk.com/wp-content/uploads/2016/02/DS-000069-ICS-43434-v1.2.pdf',
                 MPN='TDK InvenSense ICS-43434',
                 Description='TDK InvenSense MEMS Microphone, 24-bit I2S, 65 dBA SNR, LGA-6')

for a, b in [('I2S MEMS microphone (SPH0645LM4H-B)', 'I2S MEMS microphone (ICS-43434)'),
             ('SELECT (pin 2) to GND = left channel.', 'LR (pin 2) to GND = left channel.'),
             ('SELECT high = right channel', 'LR high = right channel')]:
    assert sh.text.count(a) == 1, a
    sh.text = sh.text.replace(a, b)
sh.save()
