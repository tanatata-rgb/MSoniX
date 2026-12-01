#!/usr/bin/env python3
# Run with the original BT-Lite01A emu2413.c and emu2413.h directory as argument.
import pathlib, subprocess, tempfile, sys
src=pathlib.Path(sys.argv[1]).resolve()
with tempfile.TemporaryDirectory() as d:
 p=pathlib.Path(d)/'gen.c'
 p.write_text((src/'emu2413.c').read_text()+'\nint main(void) {\n initializeTables();\n OPLL_RateConv *c=OPLL_RateConv_new(3579545/72.0,44100,2);\n printf("static const int16_t msonix_sinc_44100[4112] = {\\n");\n for(int i=0;i<4112;i++) printf("%d,%s",c->sinc_table[i],i%16==15?"\\n":" ");\n puts("};"); OPLL_RateConv_delete(c); return 0;\n}\n')
 exe=pathlib.Path(d)/'gen'
 subprocess.run(['gcc','-O3','-I',str(src),str(p),'-lm','-o',str(exe)],check=True)
 print('/* Derived from emu2413 v1.6.4, Copyright (C) 2026 Mitsutaka Okazaki; MIT. */')
 print(subprocess.check_output([str(exe)],text=True),end='')
