export default function FaqSection({open}){
 return <section id="faq"><div><h2>Besoin d’aide ?<br/>Ask <span>NARSA</span></h2>
 <button onClick={()=>open()}>Poser une question →</button></div>
 <div>{[
 ["Comment interroger l’assistant ?","Écrivez votre question ou choisissez un service pour lancer une discussion."],
 ["Puis-je suivre mon dossier ici ?","Cet assistant ne consulte aucun dossier personnel. Utilisez le portail officiel pour accéder à votre suivi."],
 ["Quelles informations puis-je partager ?","Décrivez la démarche sans indiquer de numéro de pièce d’identité, de plaque ou de coordonnées personnelles."]
 ].map(([q,a])=><details key={q}><summary>{q}</summary><p>{a}</p></details>)}</div></section>
}
