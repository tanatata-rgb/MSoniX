"""Rev.8 診断GUI。未取得データを0としない。分析・描画はPC側だけで行う。"""
import csv
import json
import time
from pathlib import Path
import tkinter as tk
from tkinter import ttk, filedialog, messagebox

# CONCEPT §10の全項目 + 出力拡張5項目。将来測定追加時もレイアウト維持。
FIELDS={
 '機器': [('model','機種名'),('fw','FWバージョン'),('protocol','プロトコル'),('cpu_mhz','CPUクロック (MHz)'),('bt_conn','Bluetooth接続状態'),('audio','音声出力方式'),('dac','DAC型式'),('volume_type','音量制御方式'),('rate','サンプルレート (Hz)'),('bits','PCMビット深度')],
 '再生': [('track','楽曲名'),('file','ファイル形式・サイズ'),('ms','演奏経過時間 (ms)'),('wall_ms','実経過時間 (ms)'),('loops','ループ回数'),('volume','PCMマスター音量'),('rhythm','FMリズムモード')],
 '演算性能': [('avg64','平均PCM生成時間 (µs/64)'),('max64','最大PCM生成時間 (µs/64換算)'),('load','平均処理負荷率 (%)'),('maxload','最大処理負荷率 (%)'),('miss','デッドライン超過回数')],
 '音声品質': [('peak','PCMピーク値'),('clip','クリッピング回数'),('under','アンダーラン（区間）'),('under_total','アンダーラン（セッション）'),('partial','PCM書込み分割回数')],
 'メモリ': [('ram_total','RAM総容量 (B)'),('heap_total','ヒープ総容量 (B)'),('heap_free','空きヒープ (B)'),('heap_min','最小観測空きヒープ (B)'),('heap_largest','最大連続空き領域 (B)'),('frag','ヒープ断片化指標 (%)')],
 'PCMバッファ': [('buf_cap','実効容量 (B)'),('buf_now','現在残量 (B)'),('buf_min','最小観測残量 (B)'),('buf_max','最大残量 (B)'),('fill','充填率 (%)')],
 'Flash': [('fs_total','FS総容量 (B)'),('fs_used','FS使用容量 (B)'),('fs_free','FS空き容量 (B)'),('file_count','格納楽曲数')],
 '応答性能': [('load_ms','楽曲ロード時間 (ms)'),('switch_ms','曲切替時間 (ms)'),('restore_us','ループ復元時間 (µs)'),('transfer_rate','転送速度 (B/s)'),('response_ms','コマンド応答時間 (ms)')],
 '通信': [('tx_rate','PC送信量 (B/s)'),('rx_rate','PC受信量 (B/s)'),('p_hz','P受信頻度 (Hz)'),('errors','解析エラー回数')]
}
GRAPHS=[('load','生成処理負荷 (%)'),('maxload','最大生成処理負荷 (%)'),('fill','PCM充填率 (%)'),('heap_free','空きヒープ (B)'),('heap_largest','最大連続空き領域 (B)'),('peak','PCMピーク（ESP初版：前段）'),('under_total','アンダーラン累積'),('response_ms','応答時間 (ms)')]

def derive(row,rate=44100):
    """共通計測値からPC側で換算。欠損値は計算しない。"""
    d=dict(row)
    if all(isinstance(d.get(k),int) and d[k]>0 for k in ('blocks','frames')) and d.get('sum_us') is not None and d.get('max_us') is not None:
        mean=d['sum_us']/d['blocks']; frames=d['frames']
        d.update(avg64=mean*64/frames,max64=d['max_us']*64/frames,load=mean*rate/frames/10000,maxload=d['max_us']*rate/frames/10000)
    if d.get('heap_free',0) and d.get('heap_largest') is not None and d['heap_largest']<=d['heap_free']:
        d['frag']=100*(1-d['heap_largest']/d['heap_free'])
    if d.get('buf_cap',0) and d.get('buf_now') is not None:d['fill']=100*d['buf_now']/d['buf_cap']
    return d

class DiagnosticsWindow:
    def __init__(self,app):
        self.app=app; self.window=tk.Toplevel(app.root); self.window.title('MSoniX Rev.8.1 診断 / Benchmark'); self.window.geometry('980x690');self.window.minsize(800,550)
        self.session=None; self.last_comm=None;self.comm_values={};self.response_points=[]
        top=ttk.Frame(self.window,padding=6);top.pack(fill='x')
        self.state=tk.StringVar(value='未接続');ttk.Label(top,textvariable=self.state).pack(side='left',padx=6)
        for text,cmd in [('DEBUG ON','DEBUG ON'),('OFF','DEBUG OFF'),('Reset','DEBUG RESET'),('能力確認','DIAGCAP')]:ttk.Button(top,text=text,command=lambda c=cmd:self.control(c)).pack(side='left',padx=2)
        self.period=tk.StringVar(value='5'); combo=ttk.Combobox(top,textvariable=self.period,values=('1','5','10'),state='readonly',width=3);combo.pack(side='left',padx=3);combo.bind('<<ComboboxSelected>>',lambda e:self.control('DEBUG '+self.period.get()))
        ttk.Label(top,text='秒').pack(side='left')
        ttk.Button(top,text='CSV保存',command=self.save_csv).pack(side='right',padx=2);ttk.Button(top,text='RAW保存',command=self.save_raw).pack(side='right',padx=2)
        self.tabs=ttk.Notebook(self.window);self.tabs.pack(fill='both',expand=True,padx=6,pady=5)
        self.vars={}
        # 51項目を3ページに分け、すべて先行配置。
        for title,sections in [('機器・再生・Flash',('機器','再生','Flash')),('演算・音声・バッファ',('演算性能','音声品質','PCMバッファ')),('メモリ・応答・通信',('メモリ','応答性能','通信'))]:
            page=ttk.Frame(self.tabs,padding=8);self.tabs.add(page,text=title)
            for i,section in enumerate(sections):
                box=ttk.LabelFrame(page,text=section,padding=8);box.grid(row=0,column=i,sticky='nsew',padx=3);page.columnconfigure(i,weight=1)
                for j,(key,label) in enumerate(FIELDS[section]):
                    ttk.Label(box,text=label).grid(row=j*2,column=0,sticky='w',pady=(4,0));v=tk.StringVar(value='---');self.vars[key]=v
                    ttk.Label(box,textvariable=v,wraplength=235).grid(row=j*2+1,column=0,sticky='w')
        gpage=ttk.Frame(self.tabs,padding=6);self.tabs.add(gpage,text='時系列グラフ');self.canvases={}
        self.graph_range=tk.StringVar(value='60');ttk.Label(gpage,text='表示秒数').grid(row=0,column=0,sticky='w');ttk.Combobox(gpage,textvariable=self.graph_range,values=('30','60','300'),state='readonly',width=6).grid(row=0,column=1,sticky='w')
        for i,(key,label) in enumerate(GRAPHS):
            box=ttk.LabelFrame(gpage,text=label);box.grid(row=1+i//2,column=i%2,sticky='nsew',padx=3,pady=3);gpage.rowconfigure(1+i//2,weight=1);gpage.columnconfigure(i%2,weight=1)
            c=tk.Canvas(box,height=90,bg='#f7f7f7',highlightthickness=0);c.pack(fill='both',expand=True);self.canvases[key]=c
        b=ttk.Frame(self.tabs,padding=12);self.tabs.add(b,text='Benchmark（準備）');ttk.Label(b,text='通常再生＋DEBUGを使った自動試験を今後実装。初版では手動計測・CSV保存が可能。',wraplength=800).pack(anchor='w',pady=8)
        self.duration=tk.StringVar(value='60');ttk.Combobox(b,textvariable=self.duration,values=('60','300','3600'),state='disabled').pack(anchor='w');
        for text in ('ベンチマーク開始','停止','過去結果との比較'):ttk.Button(b,text=text,state='disabled').pack(anchor='w',pady=5)
        raw=ttk.Frame(self.tabs);self.tabs.add(raw,text='RAWログ');self.raw=tk.Text(raw,height=10,state='disabled',wrap='none');self.raw.pack(fill='both',expand=True);self.raw_last=None
        ttk.Label(self.window,text='--- 未取得 / N/A 対象外 / 未実装 / OFF / TIMEOUT ／ ESP初版のpeak・clipはフェード前、buf_minはコールバック観測値').pack(anchor='w',padx=8)
        self.tick()

    def control(self,cmd):
        if self.app.busy:return
        self.app.run(self._control,cmd,quiet=True)
    def _control(self,port,cmd):
        ser=self.app.get_session(port)
        if ser.capabilities.get('d')!='1':raise RuntimeError('診断非対応')
        rows=self.app.command(ser,cmd,'OK '+cmd.split()[0])
        if cmd=='DIAGCAP':
            ser.diag_caps={x.split()[1]:x.split()[2] for x in rows if x.startswith('CAP ') and len(x.split())==3}
        if cmd in ('DEBUG ON','DEBUG OFF'):
            ser.diag_enabled=cmd.endswith('ON');self.app.events.put(('debug',ser.diag_enabled))
        if cmd in ('DEBUG ON','DEBUG RESET'):
            with ser.diag_lock:ser.diag_rows.clear();ser.raw_diag.clear()
    def snapshot(self):
        s=self.app.session
        if not s or s.read_error or s.port!=self.app.port.get():return None,[],[]
        with s.diag_lock:return s,list(s.diag_rows),list(s.raw_diag)
    def tick(self):
        if not self.window.winfo_exists():return
        s,rows,raw=self.snapshot();now=time.monotonic();values={};caps={}
        if s is not self.session:
            self.session=s;self.last_comm=None;self.comm_values={};self.response_points=[];self.raw_last=None
        if s:
            caps=s.capabilities;values.update(caps);values['volume_type']=caps.get('volume');values.pop('volume',None)
            if caps.get('model')=='RP2350':values['bt_conn']='N/A'
            if caps.get('dac')=='NONE':values['dac']='N/A'
            p=s.telemetry;fresh=p and now-p[0]<1.5
            if fresh:
                values.update(ms=p.ms,loops=p.loops,volume=p.volume,rhythm='ON' if p.flags&2 else 'OFF')
                if s.track and s.track[0]==p.gen and p.gen:
                    _,name,size=s.track;values.update(track=name,file=f'{Path(name).suffix[1:].upper()} / {size:,} B')
            elif p:
                for k in ('ms','loops','volume','rhythm','track','file'):values[k]='TIMEOUT'
            # 一番新しい区間のグループだけを表示（世代を混ぜない）
            if rows:
                last=rows[-1][1];ident=tuple(last.get(k) for k in ('ep','n','g'))
                for t,row in rows[-8:]:
                    if tuple(row.get(k) for k in ('ep','n','g'))==ident and (not p or row['g']==p.gen):
                        values.update(derive(row,int(caps.get('rate',44100))))
                if values.get('peak') is None and values.get('peak_pre_fade') is not None:values['peak']=f"{values['peak_pre_fade']:,} (前段)"
                if values.get('clip') is None and values.get('clip_pre_fade') is not None:values['clip']=f"{values['clip_pre_fade']:,} (前段)"
                if values.get('buf_cap') is None and values.get('buf_cfg') is not None:values['buf_cap']=f"設定 {values['buf_cfg']:,} (実効未確認)"
                if values.get('bt_conn') is not None:values['bt_conn']='接続' if values['bt_conn'] else '未接続'
                if s.diag_enabled is False:
                    for k in [x for section in ('演算性能','音声品質','メモリ','PCMバッファ') for x,_ in FIELDS[section]]:values[k]='OFF'
                elif now-rows[-1][0]>35:
                    for k in [x for section in ('演算性能','音声品質','メモリ','PCMバッファ') for x,_ in FIELDS[section]]:values[k]='TIMEOUT'
            if not rows and s.diag_enabled is False:
                for k in [x for section in ('演算性能','音声品質','メモリ','PCMバッファ') for x,_ in FIELDS[section]]:values[k]='OFF'
            if s.capacity and s.capacity[0]:values.update(fs_total=s.capacity[0],fs_used=s.capacity[1],fs_free=s.capacity[0]-s.capacity[1],file_count=s.file_count)
            values.update(response_ms=s.response_ms,transfer_rate=s.transfer_rate,errors=s.telemetry_bad)
            current=(now,s.bytes_tx,s.bytes_rx,s.telemetry_rx)
            if self.last_comm and now-self.last_comm[0]>=.9:
                dt=now-self.last_comm[0];self.comm_values=dict(zip(('tx_rate','rx_rate','p_hz'),[(current[i]-self.last_comm[i])/dt for i in range(1,4)]));self.last_comm=current
            elif not self.last_comm:self.last_comm=current
            values.update(self.comm_values)
            with s.diag_lock:self.response_points=list(s.response_history)
            self.state.set(f"{caps.get('model','?')} / DEBUG {'ON' if s.diag_enabled else 'OFF' if s.diag_enabled is False else '---'}")
        else:self.state.set('未接続')
        for k,v in self.vars.items():
            x=values.get(k)
            if x is None:
                cap=s.diag_caps.get(k) if s else None;x='未実装' if cap=='0' else 'N/A' if cap=='NA' else '---'
            if k=='bt_conn' and x in (0,1):x='接続' if x else '未接続'
            if isinstance(x,float):x=f'{x:,.2f}'
            elif isinstance(x,int):x=f'{x:,}'
            v.set(str(x))
        if raw and raw[-1]!=self.raw_last or not raw and self.raw_last is not None:
            self.raw_last=raw[-1] if raw else None;self.raw.configure(state='normal');self.raw.delete('1.0','end');self.raw.insert('end','\n'.join(raw[-300:]));self.raw.see('end');self.raw.configure(state='disabled')
        window_seconds=int(self.graph_range.get())
        for key,c in self.canvases.items():
            c.delete('all');w=max(c.winfo_width(),10);h=max(c.winfo_height(),10)
            pts=[(t,derive(r,int(caps.get('rate',44100))).get(key,r.get('peak_pre_fade') if key=='peak' else None)) for t,r in rows[-1200:]] if key!='response_ms' else self.response_points
            pts=[(t,v) for t,v in pts if isinstance(v,(int,float)) and now-t<=window_seconds]
            if not pts:c.create_text(w/2,h/2,text='--- 未取得');continue
            top=max(1,100 if key in ('load','maxload','fill') else 0,max(v for _,v in pts));coords=[]
            for t,v in pts:coords.extend((5+(w-10)*max(0,1-(now-t)/window_seconds),h-5-(h-15)*v/top))
            if len(coords)>=4:c.create_line(*coords,fill='#176291',width=2)
            else:c.create_oval(coords[0]-2,coords[1]-2,coords[0]+2,coords[1]+2,fill='#176291')
            c.create_text(5,5,anchor='nw',text=f'{top:,.1f}')
        self.window.after(1000,self.tick)
    def save_raw(self):
        s,rows,raw=self.snapshot();path=filedialog.asksaveasfilename(parent=self.window,defaultextension='.txt')
        if path:Path(path).write_text('\n'.join(raw)+'\n',encoding='utf-8')
    def save_csv(self):
        s,rows,raw=self.snapshot();path=filedialog.asksaveasfilename(parent=self.window,defaultextension='.csv')
        if not path:return
        data=[dict(pc_monotonic=t,**derive(row,int(s.capabilities.get('rate',44100)) if s else 44100)) for t,row in rows]
        keys=sorted({k for r in data for k in r}) or ['pc_monotonic','group','ep','n','g']
        with open(path,'w',encoding='utf-8-sig',newline='') as out:
            writer=csv.DictWriter(out,fieldnames=keys);writer.writeheader();writer.writerows(data)
        Path(path).with_suffix('.json').write_text(json.dumps({'device':s.capabilities if s else {},'track':s.track if s else None,'manager':'Rev8.1','rows':len(data),'export_time':time.strftime('%Y-%m-%dT%H:%M:%S%z')},ensure_ascii=False,indent=2),encoding='utf-8')
