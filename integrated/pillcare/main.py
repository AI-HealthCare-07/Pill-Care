from pathlib import Path
from contextlib import asynccontextmanager
from fastapi import Form, FastAPI,UploadFile,File,HTTPException,Response
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.responses import JSONResponse
from pydantic import BaseModel,Field
from . import db,service
@asynccontextmanager
async def lifespan(app):
    db.init(); yield
app=FastAPI(title='운전해도 되약? 통합 개발판',lifespan=lifespan)
app.add_middleware(TrustedHostMiddleware,allowed_hosts=['localhost','127.0.0.1','testserver'])
@app.middleware('http')
async def privacy(request,call_next):
    if request.method=='POST' and request.headers.get('origin') not in (None,'http://127.0.0.1:8000','http://localhost:8000'):
        return JSONResponse({'detail':'허용되지 않은 요청 출처'},status_code=403)
    response=await call_next(request); response.headers['Cache-Control']='no-store';response.headers['X-Content-Type-Options']='nosniff';return response
@app.get('/api/health')
def health(): return {'status':'ok','products':db.count()}
@app.get('/api/drugs')
def search(q:str='',inactive:bool=False): return db.search(q[:100],inactive)
@app.get('/api/drugs/{seq}')
def drug(seq:str):
    d=service.detail(seq)
    if not d: raise HTTPException(404,'제품 미확인')
    return d
@app.post('/api/ocr')
async def ocr(file:UploadFile=File(...), vision_provider:str=Form("none"), vision_consent:bool=Form(False), mode:str=Form("raw"), text_provider:str=Form("none"), text_consent:bool=Form(False)):
    try:
        data=await file.read(10*1024*1024+1)
        if mode not in ("raw","hybrid","openai","anthropic","v97"): raise ValueError("지원하지 않는 분석 모드")
        if mode in ("openai","anthropic"): text_provider=mode
        if mode in ("openai","anthropic") and not text_consent: raise ValueError("외부 OCR 원문 전송 동의가 필요합니다.")
        return await service.recognize(data, vision_provider if vision_consent else "none", mode, text_provider if text_consent else "none")
    except Exception as e:
        raise HTTPException(400,str(e) if isinstance(e,ValueError) else 'OCR 처리 실패. 설정 및 이미지 확인 후 재시도하세요.') from None
    finally: await file.close()
class Chat(BaseModel):
    ids:list[str]=Field(max_length=20); question:str=Field(min_length=1,max_length=500); use_ai:bool=False
@app.post('/api/chat')
async def chat(body:Chat):return await service.chat(body.ids,body.question,body.use_ai)

# User-facing OCR endpoint: reuse the evaluated Raw V2.2 engine.
from functools import lru_cache
from starlette.concurrency import run_in_threadpool
from . import product_index, name_v22

@lru_cache(maxsize=1)
def user_name_engine():
    return name_v22.DrugNameEngine(product_index.get_index())

@app.post('/api/user/ocr')
async def user_ocr(file:UploadFile=File(...), consent:bool=Form(False)):
    try:
        if not consent:
            raise HTTPException(400,'외부 OCR 전송 동의가 필요합니다.')
        data=await file.read(10*1024*1024+1)
        if len(data)>10*1024*1024:
            raise HTTPException(400,'이미지는 최대 10MB입니다.')
        # Existing CLOVA implementation accepts JPEG/PNG only.
        # Convert supported browser image formats without retaining a server-side file.
        import io
        from PIL import Image, ImageOps
        with Image.open(io.BytesIO(data)) as im:
            if im.width*im.height>25_000_000:
                raise ValueError('이미지 해상도가 너무 큽니다.')
            if im.format not in ('JPEG','PNG') or im.getexif().get(274,1)!=1:
                out=io.BytesIO()
                ImageOps.exif_transpose(im).convert('RGB').save(out,format='JPEG',quality=95)
                data=out.getvalue()
        result=await service.recognize(data,"none","raw","none")
        candidates=await run_in_threadpool(lambda: user_name_engine().candidates(result['raw_pages']))
        return {'mode':'v2.2','db_candidates':candidates,'raw_pages':result['raw_pages']}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(400,str(e) if isinstance(e,ValueError) else '이미지 분석 실패. 설정 및 파일을 확인하세요.') from None
    finally:
        await file.close()

app.mount('/user',StaticFiles(directory=Path(__file__).resolve().parents[1]/'web_v1',html=True),name='user_web')

app.mount('/',StaticFiles(directory=Path(__file__).resolve().parents[1]/'web',html=True),name='web')
