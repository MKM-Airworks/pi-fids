"""Pinned SSH transport without Windows console or pipe-handle deadlocks."""
import os,subprocess,tempfile,time
from pathlib import Path

def run(args,*,directory,incoming=None,output=None,max_bytes=16384,timeout=120):
    directory=Path(directory)
    with tempfile.TemporaryDirectory(prefix='ssh-io-',dir=directory) as temporary:
        t=Path(temporary);empty=t/'input';empty.write_bytes(b'')
        destination=Path(output) if output else t/'output'
        # File handles, including diagnostics, avoid Win32 OpenSSH #1748/#2448.
        options=['-v','-E',str(t/'ssh.log')]
        if incoming is None:options.append('-n')
        command=[args[0],*options,*args[1:]]
        with Path(incoming or empty).open('rb') as source,destination.open('wb') as target,(t/'stderr').open('wb') as errors:
            process=subprocess.Popen(command,stdin=source,stdout=target,stderr=errors,
                                     creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
            deadline=time.monotonic()+timeout
            try:
                while process.poll() is None:
                    if time.monotonic()>deadline or destination.stat().st_size>max_bytes:
                        raise ValueError('SSH transfer exceeded bounds')
                    time.sleep(.1)
                if process.returncode:raise ValueError('Pinned SSH command failed')
            finally:
                if process.poll() is None:process.kill()
                process.wait()
        if destination.stat().st_size>max_bytes:raise ValueError('SSH output exceeded bounds')
        if output:
            if destination.stat().st_size==0:raise ValueError('Empty transfer')
            return None
        return destination.read_bytes()

def archive_query(args,command,*,directory,incoming=None):
    import json
    return json.loads(run([*args[:-1],command],directory=directory,incoming=incoming,max_bytes=100000,timeout=30))

def fetch_archive(args,*,directory,output,max_bytes):
    import hashlib,base64,re
    info=archive_query(args,'pair-export-start',directory=directory)
    identifier=info['id'];size=info['bytes'];expected=info['sha256']
    if not re.fullmatch('[a-f0-9]{32}',identifier) or type(size) is not int or not 0<size<=max_bytes or not re.fullmatch('[a-f0-9]{64}',expected):raise ValueError('Invalid archive manifest')
    offset=0;digest=hashlib.sha256()
    def read_chunk(start):
        for attempt in range(3):
            try:
                value=archive_query(args,'pair-export-read '+identifier+' '+str(start),directory=directory)
                if value['offset']!=start:raise ValueError('Archive offset mismatch')
                body=base64.b64decode(value['body'],validate=True)
                if not 0<len(body)<=65536 or start+len(body)>size:raise ValueError('Invalid archive chunk')
                return body
            except (ValueError,OSError):
                if attempt==2:raise
    with Path(output).open('wb') as f:
        chunk=info.get('chunkBytes')
        if chunk is not None:
            if type(chunk) is not int or not 0<chunk<=8192:raise ValueError('Invalid chunk size')
            from concurrent.futures import ThreadPoolExecutor
            with ThreadPoolExecutor(max_workers=4) as pool:
                while offset<size:
                    starts=list(range(offset,min(offset+4*chunk,size),chunk))
                    bodies=list(pool.map(read_chunk,starts))
                    for start,body in zip(starts,bodies):
                        if len(body)!=min(chunk,size-start):raise ValueError('Incomplete chunk')
                        f.write(body);digest.update(body);offset+=len(body)
        else:
            while offset<size:
                body=read_chunk(offset);f.write(body);digest.update(body);offset+=len(body)
    if digest.hexdigest()!=expected:raise ValueError('Archive checksum mismatch')
    archive_query(args,'pair-export-end '+identifier,directory=directory)

def send_archive(args,*,directory,archive,max_bytes):
    import hashlib,base64,re
    p=Path(archive);size=p.stat().st_size
    if not 0<size<=max_bytes:raise ValueError('Archive too large')
    sha=hashlib.sha256(p.read_bytes()).hexdigest();x=archive_query(args,'pair-import-start '+str(size)+' '+sha,directory=directory);identifier=x['id']
    if not re.fullmatch('[a-f0-9]{32}',identifier):raise ValueError('Invalid upload identifier')
    offset=0
    with tempfile.TemporaryDirectory(prefix='ssh-upload-',dir=directory) as t,p.open('rb') as f:
        part=Path(t)/'chunk'
        while True:
            body=f.read(8192)
            if not body:break
            part.write_bytes(base64.b64encode(body));value=archive_query(args,'pair-import-write '+identifier+' '+str(offset),directory=directory,incoming=part);offset+=len(body)
            if value.get('offset')!=offset:raise ValueError('Upload offset mismatch')
    return archive_query(args,'pair-import-finish '+identifier,directory=directory)
