import { Button, Image } from 'antd'
import { useEffect, useRef, useState } from 'react'
import client from '../../api/client'

// A product's picture: the file uploaded for it when there is one, else its 图鉴 Dex picture (`url`, an address on the
// website, loaded by the browser as the Dex pages load theirs).
export default function InventoryPhoto({filename,url:dexUrl,name,large=false}:{filename?:string|null;url?:string|null;name:string;large?:boolean}) {
  const [url,setUrl]=useState(''), [failed,setFailed]=useState(false), [retry,setRetry]=useState(0)
  const [dexFailed,setDexFailed]=useState(false)
  useEffect(()=>setDexFailed(false),[dexUrl])
  const preview=useRef<HTMLDivElement>(null)
  useEffect(()=>{if(retry)preview.current?.focus()},[retry])
  useEffect(()=>{
    setUrl('');setFailed(false)
    if(!filename)return
    const controller=new AbortController()
    let objectUrl=''
    const origin=new URL(client.defaults.baseURL||'/api',window.location.href).origin
    client.get(`/hidden_imgs/${filename.split('/').map(encodeURIComponent).join('/')}`,{baseURL:origin,responseType:'blob',signal:controller.signal})
      .then(response=>{if(!controller.signal.aborted){objectUrl=URL.createObjectURL(response.data);setUrl(objectUrl)}})
      .catch(()=>{if(!controller.signal.aborted)setFailed(true)})
    return ()=>{controller.abort();if(objectUrl)URL.revokeObjectURL(objectUrl)}
  },[filename,retry])
  const imageFailed=()=>{setUrl('');setFailed(true)}
  if(!filename&&dexUrl&&!dexFailed){
    const lost=()=>setDexFailed(true)
    return large
      ?<div ref={preview} tabIndex={-1}><img className="pc-series-reference-photo" src={dexUrl} alt={`Picture of ${name}`} loading="lazy" onError={lost}/></div>
      :<img className="pc-series-thumbnail" src={dexUrl} alt="" loading="lazy" onError={lost}/>
  }
  if(!large)return !filename?null:url?<img className="pc-series-thumbnail" src={url} alt="" onError={imageFailed}/>:<span className="pc-series-photo-placeholder"/>
  return <div ref={preview} tabIndex={-1}>
    {!filename?<p className="pc-series-photo-note">还没有图片 No picture yet.</p>:url?<Image className="pc-series-reference-photo" src={url} alt={`Reference photo for ${name}`} onError={imageFailed}/>:<span className="pc-series-photo-note">{failed?<>Photo unavailable. <Button onClick={()=>setRetry(value=>value+1)}>Retry photo</Button></>:'Loading photo…'}</span>}
  </div>
}
