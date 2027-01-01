import {useState,useRef} from "react"
import ChatBox from "./components/ChatBox"
import FaqSection from "./components/FaqSection"
import logo from "./logo.png"

const services=[
 ["Permis de conduire","Renouvellement, duplicata","Comment renouveler mon permis ?","M3 5h18v14H3z M6 15q2-4 4 0 M8 9a1 1 0 1 0 .01 0 M14 10h4m-4 4h4"],
 ["Carte grise","Immatriculation, mutation","Comment changer le titulaire de ma carte grise ?","M6 2h9l4 4v16H6z M14 3v5h5 M9 12h7m-7 4h5"],
 ["Contrôle technique","Visite, centres agréés","Où passer le contrôle technique ?","M3 17v-6l3-6h12l3 6v6z M3 11h18 M6 14h2m8 0h2 M5 18v2m14-2v2"],
 ["Homologation","Réception des véhicules","Comment faire homologuer un véhicule ?","M12 2l9 4v6q-1 6-9 10-8-4-9-10V6z M8 12l3 3 5-6"]
]
export default function App(){
 const chat=useRef(),menu=useRef()
 const [draft,setDraft]=useState("")
 function open(question){
   menu.current.open=false
   chat.current.open(question)
 }
 return <>
 <header id="accueil"><div className="wrap">
 <nav><a href="#accueil"><img src={logo} alt="NARSA Services"/></a>
 <a className="home" href="#accueil">Accueil</a>
 <details ref={menu} onKeyDown={e=>{if(e.key==="Escape")menu.current.open=false}} onBlur={e=>{if(!e.currentTarget.contains(e.relatedTarget))menu.current.open=false}}>
 <summary>Services ⌄</summary><aside>{services.map(([title,,q])=><button key={title} onClick={()=>open(q)}>{title}</button>)}</aside></details>
 <a href="#faq">FAQ</a>
 <button className="yellow" onClick={()=>open()}>Mon assistant</button></nav>
 <article><h1>Vos démarches NARSA<br/><em>en toute simplicité</em></h1>
 <p>Votre assistant IA vous guide à chaque étape.</p>
 <button className="yellow" onClick={()=>open()}>Démarrer une discussion</button>
 <a className="outline" href="#services">Nos services ↓</a></article>
 </div></header>
 <main className="wrap">
 <form className="search" onSubmit={e=>{e.preventDefault();open(draft.trim());setDraft("")}}>
 <label htmlFor="ask">Comment puis-je vous aider ?</label>
 <div><input id="ask" value={draft} onChange={e=>setDraft(e.target.value)} placeholder="Ex. Comment renouveler mon permis ?"/>
 <button aria-label="Envoyer la question">➤</button></div></form>
 <h2 id="services">Accès rapide à nos services</h2>
 <section className="grid">{services.map(([title,desc,q,path])=><button key={title} onClick={()=>open(q)}>
 <svg viewBox="0 0 24 24" aria-hidden="true"><path d={path}/></svg>
 <strong>{title}</strong><small>{desc}</small>↗</button>)}</section>
 <FaqSection open={open}/>
 </main>
 <footer><div className="wrap"><img src={logo} alt="NARSA Services"/>NARSA AI Assistant · Projet étudiant<a href="#accueil">Haut de page ↑</a></div></footer>
 <ChatBox ref={chat}/>
 </>
}
