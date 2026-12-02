"""Research traction model; SI force, mass, velocity. Not an ATP model.
See vehicle_parameters.json for provenance and uncertainty."""
from dataclasses import dataclass, replace
import math
G=9.80665
@dataclass(frozen=True)
class Vehicle:
    name:str; mass_t:float; powered_t:float; cars:int; length_m:float; power_kw:float; start_accel_kmh_s:float
    resistance:str='emu_surface'; max_force_kn:float|None=None; adhesion:str='emu'; efficiency:float=.9
    @property
    def effective_kg(self):return 1000*(self.mass_t+.14*self.powered_t+.06*(self.mass_t-self.powered_t))
    def resistance_n(self,v):
        V=max(0,v)*3.6
        if self.resistance=='itx':r=(1.2334602+.0138498*V+.0001909*V*V)*self.mass_t
        elif self.resistance=='emu_surface':r=(1.65+.024*V)*self.powered_t+(.78+.0028*V)*(self.mass_t-self.powered_t)+(.028+.0078*(self.cars-1))*V*V
        elif self.resistance=='line1_scaled':return 1000*(.0016*V*V+.14*V+11)*self.cars/10
        elif self.resistance=='generic':r=(1.82+.0359*V+.000745*V*V)*self.mass_t
        else:raise ValueError('unknown resistance')
        return G*r
    def adhesion_n(self,v):
        V=max(0,v)*3.6
        mu=.245*(1+.05*V)/(1+.1*V) if self.adhesion=='emu' else .326*(1+.279*V)/(1+.367*V)
        return mu*self.powered_t*1000*G
    def force_n(self,v):
        start=self.effective_kg*self.start_accel_kmh_s/3.6+self.resistance_n(0)
        if self.max_force_kn is not None:start=min(start,self.max_force_kn*1000)
        power=self.efficiency*self.power_kw*1000/max(v,1e-9)
        return min(start,power,self.adhesion_n(v))
    def acceleration(self,v):return (self.force_n(v)-self.resistance_n(v))/self.effective_kg
    def coasting_acceleration(self,v):return -self.resistance_n(v)/self.effective_kg
VEHICLES={
 'GJ':Vehicle('321/331000 representative',320,160,8,160,4400,3),
 'BD':Vehicle('351000 representative',240,120,6,120,2400,3),
 'ITX':Vehicle('368000',360,180,8,162,4000,2,'itx'),
 'KTX':Vehicle('EMU-260',318,212,6,150.5,8150*.745699872,2,'emu_surface',226),
 'FRT':Vehicle('8500 plus assumed consist',1000,132,20,400,6600,1,'generic',450,'ac')}
MODES=('legacy','traction','traction_heavy','traction_freight','traction_ktx_csv','traction_line1')
def vehicle_for(line,mode):
    if mode=='legacy' or (line=='FRT' and mode!='traction_freight'):return None
    if line=='GJX':line='GJ'
    if line=='BD_TURN':line='BD'
    v=VEHICLES.get(line)
    if v is None:return None
    if mode=='traction_heavy':v=replace(v,mass_t=v.mass_t*1.15,powered_t=v.powered_t*1.15)
    if mode=='traction_line1' and line in ('GJ','BD'):v=replace(v,resistance='line1_scaled')
    if mode=='traction_ktx_csv' and line=='KTX':v=replace(v,power_kw=9112)
    return v
