"""One inspectable character/weapon plan shared by shopping and movement."""
from dataclasses import dataclass

BASE = {'stat_max_hp':1.5,'stat_armor':3,'stat_dodge':1.6,'stat_speed':1.2,
        'stat_hp_regeneration':1.4,'stat_lifesteal':1.4,'stat_damage':1,
        'stat_attack_speed':1,'stat_crit_chance':.8,'stat_harvesting':.6,'stat_luck':.4}
DAMAGE = ('stat_melee_damage','stat_ranged_damage','stat_elemental_damage','stat_engineering')


@dataclass
class BuildPlan:
    character: str
    style: str
    weights: dict
    families: tuple
    preferred_range: float
    explanation: str
    signature: str

    @classmethod
    def from_character(cls, data):
        weights=dict(BASE)
        wanted=set(data.get('wanted_tags',[]))
        weapons=data.get('weapons',[])
        affinity={key:0.0 for key in DAMAGE}
        for key in DAMAGE:
            if key in wanted: affinity[key]+=5
        for weapon in weapons:
            for key,scale in weapon.get('scaling',[]):
                if key in affinity: affinity[key]+=max(0,float(scale))
        for key in wanted:
            weights[key]=max(weights.get(key,0),2.0)
        main=max(affinity,key=affinity.get)
        if affinity[main] == 0:
            main='stat_ranged_damage' if any(w.get('weapon_type')==1 for w in weapons) else 'stat_melee_damage'
        for key in DAMAGE: weights[key]=3.0 if key==main else .1
        # Character penalties to a stat's gain make investments less useful.
        for effect in data.get('effects',[]):
            key=effect.get('key','')
            if effect.get('custom_key')=='stat_gain' and key in weights:
                weights[key]*=max(0,1+float(effect.get('value',0))/100)
        for banned in data.get('banned_upgrades',[]):
            key=banned.replace('upgrade_','stat_',1)
            if key in weights: weights[key]=0
        style={'stat_melee_damage':'melee skirmisher','stat_ranged_damage':'ranged kiter',
               'stat_elemental_damage':'elemental kiter','stat_engineering':'engineering survivor'}[main]
        distance=145 if main=='stat_melee_damage' else 250
        name=data.get('id','unknown')
        families=tuple(sorted(set(w.get('weapon_id') for w in weapons if w.get('weapon_id'))))
        preferred=', '.join(sorted(wanted)) or main
        explanation=f'{name}: {style}; prioritize {preferred}, matching weapon scaling, then health/armor; preserve existing weapon families.'
        return cls(name,style,weights,families,distance,explanation,name+':'+style)

    def score(self, offer):
        score=0.0
        reasons=[]
        if offer.get('weapon_id'):
            matches=[self.weights.get(k,0)*float(scale) for k,scale in offer.get('scaling',[])]
            synergy=sum(matches)
            if synergy<.5 and offer['weapon_id'] not in self.families:
                return -20,'weapon does not fit damage plan'
            score=8+synergy*4+float(offer.get('tier',0))*2
            if offer['weapon_id'] in self.families:
                score+=10
                reasons.append('matches equipped weapon family')
            reasons.append('scales with build stats')
        for effect in offer.get('effects',[]):
            # Only plain additive stats: do not mistake conditional or
            # replacement effects for unconditional stat gains.
            if effect.get('custom_key') or effect.get('storage_method',0)!=0: continue
            key=effect.get('key','')
            value=float(effect.get('value',0))
            weight=self.weights.get(key,0)
            contribution=weight*value
            score+=contribution
            if abs(contribution)>0:
                reasons.append(f'{key} {value:+g}')
        return score,', '.join(reasons) or 'no recognized build benefit'


def choose_action(state, plan):
    phase=state.get('phase')
    offers=state.get('offers',[])
    if phase=='shop' and state.get('ready'): return None
    if phase=='shop' and state.get('busy'): return None
    candidates=[]
    for offer in offers:
        if phase=='shop' and not (offer.get('affordable') and offer.get('legal')): continue
        score,reason=plan.score(offer)
        value=score/max(1,float(offer.get('price',1))) if phase=='shop' else score
        candidates.append((value,score,offer,reason))
    best=max(candidates,key=lambda c:c[0]) if candidates else None
    if phase=='shop':
        if best and best[1]>0:
            return {'action':'buy','token':best[2]['token'],'reason':best[3]}
        return {'action':'ready','reason':'Save remaining currency; no useful affordable offers'}
    if phase=='upgrade' and best:
        return {'action':'choose','token':best[2]['token'],'reason':best[3]}
    if phase=='crate' and best:
        return {'action':'take' if best[1]>0 else 'recycle','token':best[2]['token'],'reason':best[3]}
    return None
