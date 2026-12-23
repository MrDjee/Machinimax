"""Noms lisibles des effets et des sons du jeu (Scene Creator) : leurs noms de fichier, en anglais, traduits mot a mot.
"DOOR_CREAK_01" -> "Porte : grincement 1" ; en anglais "Door: creak 1". Mot inconnu : garde tel quel."""
import functools, re

FR = dict(x.split("=") for x in """
aft=arriere|area=zone|arm=bras|artillery=artillerie|atomic=atomique|autumn=automne|bath=bain|battlefield=champ de bataille|bdraft=retour de flammes|big=grand|billowing=en volutes|black=noir|
blaze=brasier|blue=bleu|blugrn=bleu-vert|bodyburn=corps en feu|bolt=trait|brakelamp=feu stop|break=cassé|breaking=brisé|brick=brique|bullet=balle|bulletstrike=impact de balle|bumfire=feu aux fesses|
burning=en feu|burningman=homme en feu|burst=rafale|campfire=feu de camp|car=voiture|cargo=cargo|cig=cigarette|ddraft=souffle|dirt=terre|doorsmoke=fumée de porte|doorway=encadrement de porte|downdraft=souffle vers le bas|
dustsettle=poussière qui retombe|electrical=arc électrique|eng=réacteur|engine=moteur|explosion=explosion|explsn=explosion|extinguisher=extincteur|falling=chute|fast=rapide|fenderbender=tôle froissée|fire=feu|flare=fusée éclairante|
flash=éclair|floor=sol|glass=verre|globe=globe|grenade=grenade|gutter=gouttière|hand=main|head=tête|headlamp=phare|heavy=fort|heli=hélicoptère|hose=lance|impact=impact|indicator=clignotant|jungleleaf=feuilles de jungle|kettle=bouilloire|
laser=laser|leaves=feuilles|leg=jambe|light=lumière|lighter=briquet|litter=détritus|machinegun=mitrailleuse|medium=moyen|metal=métal|mid=moyen|min=miniature|mini=miniature|miniature=miniature|mp=pistolet-mitrailleur|mud=boue|
mum=vaisseau mère|mumattacks=attaque du vaisseau mère|muzzle=canon|muzzleflash=flamme de tir|oilcan=bidon d'huile|particles=particules|pass=passage|petrol=essence|pistol=pistolet|plasmaball=boule de plasma|police=police|pour=versé|
raging=violent|rain=pluie|recoil=recul|red=rouge|rich=dense|rock=roche|rocket=roquette|run=course|sand=sable|saucer=soucoupe|search=projecteur|shotgun=fusil à pompe|shower=douche|slide=glissade|slow=lent|smg=mitraillette|smoke=fumée|
space=espace|spce=espace|sparks=étincelles|sparkshower=pluie d'étincelles|sparky=étincelles|sprinklers=arroseurs|squib=impact|steam=vapeur|stone=pierre|strobe=stroboscope|torso=torse|tran=transport|tyres=pneus|tyresmoke=fumée de pneus|
wall=mur|water=eau|wind=vent|window=fenêtre|wood=bois|yell=jaune|sidesmoke=fumée de côté|slowupsmoke=fumée lente|upsmoke=fumée montante|smallbluesmoke=petite fumée bleue|smalldarksmoke=petite fumée noire|blazesmall=petit brasier|
leftarmlow=avant-bras gauche|leftarmup=bras gauche|leftleglow=mollet gauche|leftlegup=cuisse gauche|rightarmlow=avant-bras droit|rightarmup=bras droit|sensei=sensei|feu=feu animé|on=en|
activate=mise en marche|admire=admiration|air=air|alarm=alarme|alien=extraterrestre|angry=en colère|answer=décrocher|applause=applaudissements|approach=approche|away=au loin|axe=hache|baby=bébé|back=retour|backdraft=retour de flammes|
ball=ballon|bang=choc|bar=bar|bark=aboiement|bashing=coups d'objet|basketball=basket|beachball=ballon de plage|beat=battement|bed=lit|beep=bip|beeps=bips|belch=rot|bell=cloche|bells=cloches|bingbong=carillon|bite=bouchée|body=corps|
bodyfall=chute de corps|bone=os|booing=huées|book=livre|bottle=bouteille|bounce=rebond|box=boîte|boxes=cartons|brake=frein|breathe=respiration|briefcase=mallette|brrrr=frisson|brush=balai|building=bâtiment|bullets=balles|burger=hamburger|
button=bouton|buzz=bourdonnement|cab=armoire|camera=caméra|cam=appareil photo|can=canette|card=carte|carpet=moquette|carriage=chariot|case=étui|catapult=catapulte|chair=chaise|chalk=craie|change=changement|channel=chaîne|cheer=acclamations|
chest=coffre|chicken=poulet|chink=tintement|chip=puce|chirp=bip|chop=coup|cigarette=cigarette|circuits=circuits|clapperboard=clap|clasp=serrer|clean=nettoyage|clink=tintement|clock=réveil|close=fermeture|closing=fermeture|clothes=vêtements|
clucking=caquètement|cock=armement|cocking=armement|cocktail=cocktail|coin=pièce|computer=ordinateur|concrete=béton|constant=continu|cough=toux|count=comptage|crack=craquement|crash=fracas|crate=caisse|crawl=ramper|creak=grincement|
crowd=foule|cruise=roulement|crunch=croquer|cry=pleurs|cupboard=placard|curtain=rideau|cut=coupure|cutlery=couverts|deal=distribution|death=mort|debris=débris|dial=cadran|dig=creuser|dispense=distribution|dog=chien|door=porte|doors=portes|
down=bas|draw=sortie|drink=boisson|drive=conduite|drop=lâché|drowned=noyade|drumming=tapotement|drunk=ivre|dry=à vide|dumbell=haltère|dump=vider|dumpster=benne|dunk=panier|dustbin=poubelle|earth=terre|eat=manger|effort=effort|
eject=éjection|electricity=électricité|elevator=ascenseur|enhancer=renfort|evil=maléfique|exhale=souffle|explode=explosion|extinguish=extinction|face=visage|faceslap=gifle|fall=chute|fart=pet|female=femme|fence=grillage|filing=classeur|
finger=doigt|fingers=doigts|fired=en feu|fist=poing|fizz=pétillement|flag=drapeau|flap=battement|flip=retourner|flipper=flipper|flush=chasse d'eau|flying=volante|foot=pied|footstep=pas|footsteps=pas|fork=fourchette|fountain=fontaine|
futuristic=futuriste|fuzz=friture|gasp=halètement|gauge=jauge|gear=vitesse|generic=générique|gentle=doux|gently=doucement|getfag=prendre une cigarette|getpacket=prendre le paquet|gong=gong|gorilla=gorille|grab=saisir|grass=herbe|
griddle=plaque chaude|groaning=gémissement|growl=grognement|gun=arme|hammer=marteau|handbreak=frein à main|handclap=claquement de mains|handle=poignée|handling=manipulation|hands=mains|hang=accrocher|happy=joie|hard=fort|hatch=trappe|
hello=allô|help=à l'aide|hit=choc|horn=klaxon|horror=horreur|horse=cheval|hospital=hôpital|hovver=vol stationnaire|howl=hurlement|humph=grommellement|idle=au ralenti|int=intérieur|jam=enrayer|jingle=tintement|junk=bric-à-brac|key=touche|
keyboard=clavier|keys=touches|kfu=kung-fu|kick=coup de pied|kill=coup mortel|kiss=baiser|knife=couteau|knock=frapper|knuckles=phalanges|land=atterrissage|large=grand|lasers=lasers|laugh=rire|launcher=lanceur|lay=poser|leather=cuir|
lift=lever|load=chargement|lock=serrure|locker=casier|long=long|loop=en boucle|low=grave|mailbox=boîte aux lettres|male=homme|man=homme|mat=tapis|match=allumette|microwave=micro-ondes|missile=missile|moan=plainte|mobile=portable|
modern=moderne|monster=monstre|motorola=radio|mount=monter|mouth=bouche|move=déplacer|muffled=étouffé|mumble=marmonnement|nail=clou|nature=nature|neck=cou|news=infos|newspaper=journal|note=note|off=arrêt|old=ancien|open=ouverture|
paddle=palette|page=page|paint=peinture|paintbrush=pinceau|pant=halètement|paper=papier|passby=passage|pavement=trottoir|pedal=pédale|peekaboo=coucou|peel=démarrage|pen=stylo|pencil=crayon|perfume=parfum|phone=téléphone|photo=photo|
piano=piano|pick=crochetage|pickup=prise|picture=tableau|pin=goupille|pinball=flipper|plank=planche|plastic=plastique|plate=assiette|plode=explosion|press=appui|pretend=imité|protest=manifestation|pull=tirer|pullaway=démarrage|
punch=coup de poing|put=poser|putdown=poser|quick=rapide|radio=radio|random=au hasard|rattle=secousse|ray=rayon|ready=prêt|reload=rechargement|remove=retirer|replace=ranger|rev=accélération|reverse=marche arrière|revolve=rotation|
ricochet=ricochet|ride=trajet|ring=sonnerie|roar=rugissement|robot=robot|rocking=bascule|roll=roulade|rope=corde|rotors=rotors|rub=frotter|rummage=fouiller|rush=souffle|rustle=froissement|safe=coffre-fort|saloon=saloon|scanner=scanner|
school=école|scrape=raclement|scratch=grattement|scream=cri|scribble=gribouillage|seat=siège|servo=servomoteur|setdown=poser|sex=soupirs|shake=secouer|shampoo=shampoing|shears=cisailles|sheets=draps|shelf=étagère|shell=douille|ship=vaisseau|
short=court|shove=bousculade|shuffle=mélange|sigh=soupir|sign=pancarte|siren=sirène|sit=s'asseoir|skid=dérapage|slab=dalle|slam=claquement|slap=claque|sleeve=manche|slit=tranchée|slurp=aspiration|small=petit|smash=brisé|snap=claquement|
snarl=grondement|sneeze=éternuement|sniff=reniflement|snore=ronflement|snort=ébrouement|soft=doux|spade=pelle|spatula=spatule|spinning=toupie|spit=crachat|splash=éclaboussure|spray=vaporisateur|squeak=couinement|squeal=crissement|
squeeze=presser|squelch=giclement|stab=coup de couteau|start=démarrage|stick=bâton|stomp=piétinement|stop=arrêt|stroke=brasse|stub=écraser|stuffface=goinfrerie|stuff=remplir|stunt=cascade|stuntman=cascadeur|subway=métro|sweep=balayage|
swim=nage|swish=souffle|switch=interrupteur|syringe=seringue|table=table|tannoy=haut-parleur|tap=robinet|tapping=tapotement|telephone=téléphone|throat=gorge|throttled=étranglé|throw=lancer|thunderclap=tonnerre|tile=carrelage|tilt=bascule|
toilet=toilettes|trailer=caravane|trash=ordures|trashcan=poubelle|tray=plateau|tube=tube|tuning=réglage|turn=tourner|tv=télé|type=frappe|typewriter=machine à écrire|umbrealla=parapluie|up=haut|vampire=vampire|vend=distributeur|
vomit=vomissement|walk=marche|war=guerre|watering=arrosoir|werewolf=loup-garou|wheel=roue|whimper=gémissement|whinny=hennissement|whistle=sifflet|wipe=essuyer|wolf=loup|x=explosion|yaa=cri d'attaque|yawn=bâillement|zap=décharge|
zippo=briquet|zombie=zombie|leafs=feuilles|self=soi|street=rue|impacts=impacts|unjam=désenrayer|linteau=en haut|montant=côtés|noise=bruit|shoot=tir|take=prendre|shop=boutique|new=neuf|newest=récent|set=poser|test=essai|speak=parole|along=feuilleter|thum=pouce|roof=toit|steering=direction|check=contrôle|movement=mouvement|lie=allongé|bad=fausse|tree=arbre|win=gagné|in=entrée|out=sortie|glassy=verre|curtains=rideaux|death ray=rayon de la mort|afterburners=postcombustion|atm=distributeur de billets|cpr=défibrillateur|marsh=marais|clank=cliquetis|scr=vaisseau|cr=croiseur|tz=vaisseau|cam=appareil photo
""".replace("\n", "").strip("|").split("|"))
EN = {"unjam": "unjam", "linteau": "top", "montant": "sides", "explsn": "explosion", "spce": "space", "ddraft": "downdraft", "bdraft": "backdraft", "eng": "engine", "tran": "transport", "mum": "mothership", "mumattacks": "mothership attack", "blugrn": "blue-green", "feu": "animated fire", "min": "miniature",
      "mid": "medium", "hovver": "hover", "kfu": "kung fu", "heli": "helicopter", "cig": "cigarette", "getfag": "get cigarette", "getpacket": "get packet", "umbrealla": "umbrella", "x": "explosion", "plode": "", "yell": "yellow", "cr": "cruiser", "scr": "ship", "tz": "ship", "smg": "submachine gun"}
SANS = {"rph", "meta", "a", "b", "e", "h", "v", "l", "r", "s", "m", "nomesh", "lsr", "fbb", "sfx"}


@functools.lru_cache(maxsize=4096)
def titre(nom, langue):
    n = re.sub(r"^META_SEX_", "", nom).lower().replace("run_on_fire", "burningman_run").replace("x_plode", "x").replace("un_jam", "unjam").replace("doorway_h", "doorway linteau").replace("doorway_v", "doorway montant").replace("doorway ", "doorway_")
    if n == "e":
        return nom
    mots = []
    for i, m in enumerate(t for t in re.split(r"_+|(?<=[a-z])(?=\d)|(?<=\d)(?=[a-z])", n) if t):
        if m.isdigit():
            mots.append(str(int(m)))
        elif m not in SANS:
            mots.append(FR.get(m, m) if langue == "fr" else EN.get(m, m))
    mots = [m for m in mots if m]
    if not mots:
        return nom
    tete, reste = mots[0], " ".join(mots[1:])
    texte = tete + ((" : " if langue == "fr" else ": ") + reste if re.search(r"[^\d ]", reste) else " " + reste if reste else "")
    return texte[:1].upper() + texte[1:]
