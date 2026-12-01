2350VGM 17-channel meters (Contrail)
FM 1-9, PSG 1-3, SCC 1-5 shown on SH1106 128x64.
Core0 samples each emulator's ch_out[] once per PCM sample and publishes
per-block peak values via a sequence-counter snapshot to Core1.
Display scaling only; audio mix unchanged.
OPLL rhythm mode: FM 7-9 do not separately represent 5 drum voices.
This build is source-edited but NOT compiled or hardware-tested.
If rendering cost rises, reduce meter sampling to once per 4 PCM samples.
