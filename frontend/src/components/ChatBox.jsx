import {forwardRef,useImperativeHandle,useState,useRef,useEffect} from "react"
import {sendChatMessage} from "../services/api"
import FeedbackBox from "./FeedbackBox"

function guide(q){
 const topic=[[/permis/i,"Permis de conduire"],[/carte grise|mutation/i,"Carte grise"],[/technique/i,"Contrôle technique"],[/homolog/i,"Homologation"]].find(([re])=>re.test(q))
 return topic ? "Sur le portail NARSA Services, ouvrez « Services », puis « "+topic[1]+" » pour consulter les démarches disponibles." : "Le moteur IA est indisponible. Je peux vous orienter vers les rubriques permis, carte grise, contrôle technique et homologation."
}
export default forwardRef(function ChatBox(_,ref){
 const modal=useRef(),log=useRef(),field=useRef()
 const [items,setItems]=useState([]),[busy,setBusy]=useState(false)
 async function send(text){
   if(!text||busy)return
   setItems(old=>[...old,{text,user:true}])
   setBusy(true)
   let reply
   try{
    const data=await sendChatMessage(text)
    if(data.status!=="not_configured")reply=data.answer
   }catch{/* Local guidance remains available offline. */}
   setItems(old=>[...old,{text:reply||guide(text),local:!reply}])
   setBusy(false)
 }
 useImperativeHandle(ref,()=>({open(q){
   modal.current.showModal()
   field.current.focus()
   send(q)
 }}))
 useEffect(()=>{log.current.scrollTop=log.current.scrollHeight},[items])
 return <dialog ref={modal} aria-label="NARSA AI Assistant">
 <div className="bar">NARSA AI Assistant<button aria-label="Fermer" onClick={()=>modal.current.close()}>×</button></div>
 <section ref={log} role="log"><p>Bonjour ! Quelle démarche souhaitez-vous effectuer ?</p>
 {items.map(({text,user,local},i)=><div key={i}><p className={user?"mine":""}>{local&&<b>Guide local · Démo<br/></b>}{text}</p>{!user&&<FeedbackBox/>}</div>)}
 {busy&&<p>Recherche en cours…</p>}</section>
 <form onSubmit={e=>{e.preventDefault();send(field.current.value.trim());field.current.value=""}}>
 <input ref={field} readOnly={busy} aria-label="Message" placeholder="Votre question…"/><button disabled={busy}>Envoyer</button></form>
 </dialog>
})
