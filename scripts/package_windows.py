"""Build a self-contained portable folder from the project environment."""
from pathlib import Path
import os
import shutil
import subprocess
import sys
import argparse

root=Path(__file__).resolve().parents[1]
parser=argparse.ArgumentParser()
parser.add_argument('--destination',default='dist/TabForge')
options=parser.parse_args()
dest=(root/options.destination).resolve()
if not dest.is_relative_to((root/'dist').resolve()):
    raise ValueError('Destination must stay inside the project dist directory')
base=Path(sys.base_prefix)
runtime=dest/'runtime'
runtime.mkdir(parents=True,exist_ok=True)
def tree(src,target):
    shutil.copytree(src,target,dirs_exist_ok=True,ignore=shutil.ignore_patterns('__pycache__','*.pyc','.git'))

for pattern in ('*.dll','*.pyd','python.exe','pythonw.exe','LICENSE*'):
    for file in base.glob(pattern): shutil.copy2(file,runtime)
tree(base/'DLLs',runtime/'DLLs')
lib=runtime/'Lib'
lib.mkdir(exist_ok=True)
for entry in (base/'Lib').iterdir():
    if entry.name in ('site-packages','__pycache__','test','idlelib','turtledemo','ensurepip'): continue
    if entry.is_dir(): tree(entry,lib/entry.name)
    elif entry.is_file(): shutil.copy2(entry,lib)
tree(root/'.venv/Lib/site-packages',lib/'site-packages')
for folder in ('src','web','node_modules/@coderline/alphatab'):
    tree(root/folder,dest/folder)
(dest/'docs').mkdir(exist_ok=True)
for name in ('architecture.md','technique_notation.md','third-party.md'):
    shutil.copy2(root/'docs'/name,dest/'docs'/name)
tools=dest/'tools'
tools.mkdir(exist_ok=True)
node=Path(shutil.which('node'))
shutil.copy2(node,tools/'node.exe')
for license in node.parent.glob('LICENSE*'): shutil.copy2(license,tools)
shutil.copy2(root/'packaging/boot.py',dest)
shutil.copy2(root/'docs/third-party.md',dest)
shutil.copy2(root/'README.md',dest/'README.md')
csc=Path(os.environ['WINDIR'])/'Microsoft.NET/Framework64/v4.0.30319/csc.exe'
subprocess.run([str(csc),'/nologo','/target:winexe','/reference:System.Windows.Forms.dll',
                '/out:'+str(dest/'TabForge.exe'),str(root/'packaging/Launcher.cs')],check=True)
print(dest/'TabForge.exe')
