import {useState} from "react"
export default function FeedbackBox(){
 const [vote,setVote]=useState("")
 function save(value){
   try {
    const key="narsa.feedback."+value
    localStorage.setItem(key,String(Number(localStorage.getItem(key))+1))
    setVote("Merci ! Avis enregistré sur cet appareil.")
   }catch{setVote("Stockage local indisponible.")}
 }
 return <small role="status">{vote||<>Réponse utile ? {["Oui","Non"].map(v=><button key={v} onClick={()=>save(v)}>{v}</button>)}</>}</small>
}
