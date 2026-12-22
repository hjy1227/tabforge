"""Optional outside services and local audio analysis. No automatic uploads."""
import base64
import json
from pathlib import Path
import subprocess
from urllib.parse import urlparse
import uuid
import numpy as np


def fetch_video(url,directory,cancel,progress):
    if cancel():raise InterruptedError('已取消')
    from yt_dlp import YoutubeDL
    u=urlparse(url)
    hosts=('youtube.com','youtu.be','bilibili.com','b23.tv')
    if u.scheme!='https' or not any(u.hostname==h or (u.hostname or '').endswith('.'+h) for h in hosts):
        raise ValueError('请输入 HTTPS 哔哩哔哩或 YouTube 链接')
    output=Path(directory)/('TabForge-'+uuid.uuid4().hex[:12]+'.%(ext)s')
    def hook(info):
        if cancel(): raise InterruptedError('已取消')
        size=info.get('total_bytes') or info.get('total_bytes_estimate')
        if size: progress(min(99,round(100*info.get('downloaded_bytes',0)/size)))
    opts=dict(noplaylist=True,quiet=True,no_warnings=True,restrictfilenames=True,
              format='best[ext=mp4]/best',outtmpl=str(output),progress_hooks=[hook],
              socket_timeout=15,retries=1)
    from tempfile import TemporaryDirectory
    with TemporaryDirectory(dir=directory) as stage:
        opts['outtmpl']=str(Path(stage)/output.name)
        with YoutubeDL(opts) as client:
            info=client.extract_info(url,download=True)
            path=Path(client.prepare_filename(info)).resolve()
        if cancel():raise InterruptedError('已取消')
        if path.parent!=Path(stage).resolve() or not path.is_file():
            raise ValueError('下载失败，请导入已获授权的本地视频')
        return str(path.rename(Path(directory)/path.name))


def audio_tempo(path,cancel,progress):
    import imageio_ffmpeg
    cmd=[imageio_ffmpeg.get_ffmpeg_exe(),'-nostdin','-v','error','-i',str(path),
         '-vn','-t','120','-ac','1','-ar','8000','-f','s16le','pipe:1']
    chunks=[]
    with subprocess.Popen(cmd,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,
                          creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0)) as proc:
        while True:
            if cancel(): proc.kill(); raise InterruptedError('已取消')
            data=proc.stdout.read(16384)
            if not data: break
            chunks.append(data); progress(min(95,len(chunks)*100//118))
        if proc.wait(): raise ValueError('无法解码音轨')
    samples=np.frombuffer(b''.join(chunks),np.int16).astype(float)
    if len(samples)<32000: raise ValueError('有效音频不足四秒')
    windows=np.lib.stride_tricks.sliding_window_view(samples,512)[::160]
    spec=np.log1p(np.abs(np.fft.rfft(windows*np.hanning(512))))
    flux=np.maximum(0,np.diff(spec,axis=0)).sum(axis=1)
    flux-=flux.mean()
    corr=np.correlate(flux,flux,mode='full')[len(flux)-1:]
    lag=int(np.argmax(corr[15:51]))+15
    if corr[0]<=0 or corr[lag]/corr[0]<.15: raise ValueError('没有稳定的节拍候选')
    return round(3000/lag)


def validate_endpoint(base):
    u=urlparse(base)
    if u.username or u.password or u.query or u.fragment or not u.hostname:
        raise ValueError('API 地址无效')
    if u.scheme!='https' and not (u.scheme=='http' and u.hostname in ('localhost','127.0.0.1','::1')):
        raise ValueError('远程 API 需要 HTTPS')


def api_request(base,key,model,png=None):
    import requests
    validate_endpoint(base)
    headers={'Authorization':'Bearer '+key}
    if png is None:
        response=requests.get(base.rstrip('/')+'/models',headers=headers,timeout=15,allow_redirects=False)
    else:
        content=[{'type':'text','text':'Read the one highlighted bass TAB glyph. Return JSON with fret as an integer 0-36 or null when uncertain.'},
                 {'type':'image_url','image_url':{'url':'data:image/png;base64,'+base64.b64encode(png).decode()}}]
        response=requests.post(base.rstrip('/')+'/chat/completions',headers=headers,
            json={'model':model,'messages':[{'role':'user','content':content}],'temperature':0},
            timeout=30,allow_redirects=False)
    if response.status_code!=200: raise ValueError(f'API 返回 HTTP {response.status_code}')
    if png is None: return '连接成功'
    value=json.loads(response.json()['choices'][0]['message']['content'])['fret']
    if value is None: return 'AI 无法确认品位'
    if type(value) is not int or not 0<=value<=36: raise ValueError('API 返回的品位无效')
    return f'AI 建议品位 {value}，请对照原图后手动确认'
