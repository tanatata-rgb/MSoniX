#!/usr/bin/env python3
# Generate from BT-Lite02A source directory, using original table initialization.
import pathlib, subprocess, tempfile, sys
src=pathlib.Path(sys.argv[1]).resolve()
code=r"""
int main(void) {
 initializeTables();
 puts("/* Derived from emu2413 v1.6.4, Copyright (C) 2026 Mitsutaka Okazaki; MIT. See LICENSE-emu2413-develop.txt. */");
 #define WAVE(n) printf("static const uint16_t " #n "[PG_WIDTH] = {\n"); for(int i=0;i<PG_WIDTH;i++) printf("%u,%s",(unsigned)n[i],i%16==15?"\n":" "); puts("};");
 WAVE(fullsin_table) WAVE(halfsin_table)
 puts("static const uint16_t tll_table[128][4] = {");
 for(int i=0;i<128;i++) printf("{%u,%u,%u,%u},\n",tll_table[i][0],tll_table[i][1],tll_table[i][2],tll_table[i][3]); puts("};");
 puts("static const int32_t rks_table[16][2] = {");
 for(int i=0;i<16;i++) printf("{%d,%d},\n",rks_table[i][0],rks_table[i][1]); puts("};");
 puts("static const OPLL_PATCH default_patch[3][38] = {");
 for(int i=0;i<3;i++){ puts("{"); for(int j=0;j<38;j++){ OPLL_PATCH p=default_patch[i][j]; printf("{%u,%u,%u,%u,%u,%u,%u,%u,%u,%u,%u,%u,%u},\n",p.TL,p.FB,p.EG,p.ML,p.AR,p.DR,p.SL,p.RR,p.KR,p.KL,p.AM,p.PM,p.WS); } puts("},"); } puts("};");
 return 0;
}
"""
with tempfile.TemporaryDirectory() as d:
 p=pathlib.Path(d)/'gen.c'; p.write_text((src/'emu2413.c').read_text()+code)
 exe=pathlib.Path(d)/'gen'; subprocess.run(['gcc','-O3','-I',str(src),str(p),'-lm','-o',str(exe)],check=True)
 print(subprocess.check_output([str(exe)],text=True),end='')
