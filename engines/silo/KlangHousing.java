// SPDX-License-Identifier: GPL-2.0-only
import java.io.*;
import java.util.*;
import de.tum.bgu.msm.simulator.Simulator;
import de.tum.bgu.msm.utils.SiloUtil;
import de.tum.bgu.msm.utils.TimeTracker;
import de.tum.bgu.msm.events.MicroEvent;
import de.tum.bgu.msm.models.EventModel;
import de.tum.bgu.msm.data.development.DevelopmentImpl;
import de.tum.bgu.msm.data.dwelling.DwellingType;
import de.tum.bgu.msm.models.realEstate.construction.DefaultConstructionDemandStrategy;
import de.tum.bgu.msm.models.realEstate.pricing.DefaultPricingStrategy;
import de.tum.bgu.msm.models.relocation.moves.*;

/** An event model registered with the SILO simulator. Counts are real household units.
 *  A stratified weighted household represents up to roughly 'packet' households. */
public final class KlangHousing implements EventModel<KlangHousing.Move> {
    enum Unit implements DwellingType {
        BUDGET(.04f), MARKET(.05f);
        final float structuralVacancy;
        Unit(float vacancy) { structuralVacancy = vacancy; }
        public float getAreaPerDwelling() { return 0; } // capacity is measured in dwellings
        public float getStructuralVacancyRate() { return structuralVacancy; }
    }
    static final class Zone {
        final String id;
        final int households, stock;
        final double medianIncome, carShare, capacityShare;
        final int[] occupied = new int[2], dwellings = new int[2];
        final double[] rent = new double[2], access = new double[2];
        final double marketableFraction;
        int completions, movedIn, movedOut, pricedOut;
        double rezoning, previousCapacityRelease;
        DevelopmentImpl land;
        Zone(String[] s, double response) {
            id=s[0]; households=Integer.parseInt(s[1]); stock=Integer.parseInt(s[2]);
            medianIncome=Double.parseDouble(s[3]); carShare=Double.parseDouble(s[4]);
            rent[0]=Double.parseDouble(s[5]); rent[1]=Double.parseDouble(s[6]);
            capacityShare=Double.parseDouble(s[7]); marketableFraction=Double.parseDouble(s[8]);
            var permissions=new HashMap<DwellingType,Boolean>();
            for (Unit t : Unit.values()) permissions.put(t,true);
            land=new DevelopmentImpl(0,(int)Math.round(stock*capacityShare*response),permissions,true);
        }
    }
    static final class Household {
        int zone, type; final int id, weight, group, home; final boolean car; final double income;
        Household(int id,int weight,int group,boolean car,double income,int home,int zone,int type) {
            this.id=id;this.weight=weight;this.group=group;this.car=car;this.income=income;
            this.home=home;this.zone=zone;this.type=type;
        }
    }
    record Move(Household household) implements MicroEvent {}
    final List<Zone> zones = new ArrayList<>();
    final List<Household> households = new ArrayList<>();
    final DefaultConstructionDemandStrategy construction=new DefaultConstructionDemandStrategy();
    final DefaultPricingStrategy pricing=new DefaultPricingStrategy();
    final DefaultMovesStrategy moves=new DefaultMovesStrategy();
    final DefaultDwellingProbabilityStrategy dwellingChoice=new DefaultDwellingProbabilityStrategy(1);
    final RegionProbabilityStrategyImpl regionChoice;
    final long seed;
    final double response;
    final int packet;
    int target, year;
    KlangHousing(long seed,double response,int packet) {
        this.seed=seed;this.response=response;this.packet=packet;regionChoice=new RegionProbabilityStrategyImpl(response);
    }
    // Stable household-year variates separate location response from random seed changes.
    double draw(int id,int year,int stream) {
        long key=seed ^ ((long)id*0x632BE59BD9B4E019L) ^ ((long)year*0x9E3779B97F4A7C15L) ^ ((long)stream*0xC6BC279692B5CC83L);
        return new SplittableRandom(key).nextDouble();
    }
    Household create(int weight,int home,boolean initiallyHoused) {
        Zone z=zones.get(home);int id=households.size();
        double q=draw(id,2025,1);int group=q<.4?0:q<.8?1:2;
        double income=z.medianIncome*(group==0?.55:group==1?1:1.9);
        boolean car=draw(id,2025,2)<Math.max(0,Math.min(1,z.carShare+(group-0.8)*.12));
        int type=group==0||draw(id,2025,3)<.15?0:1;
        var h=new Household(id,weight,group,car,income,home,initiallyHoused?home:-1,type);
        if(initiallyHoused) z.occupied[type]+=weight;
        households.add(h);return h;
    }
    public void setup() {
        for(int i=0;i<zones.size();i++) {
            Zone z=zones.get(i);int n=Math.max(1,(int)Math.round((double)z.households/packet));
            for(int j=0;j<n;j++) create(z.households/n+(j<z.households%n?1:0),i,true);
            int vacant=z.stock-z.households;
            if(vacant<0) throw new IllegalArgumentException("Stock below households for "+z.id);
            z.dwellings[0]=z.occupied[0]+(int)Math.round(vacant*.45);
            z.dwellings[1]=z.stock-z.dwellings[0];
        }
    }
    int usableVacant(Zone z,int t) {
        // Keep structurally unavailable stock out of household search.
        int unavailable=(int)Math.round((z.stock-z.households)*(1-z.marketableFraction)*(t==0?.45:.55));
        return Math.max(0,z.dwellings[t]-z.occupied[t]-unavailable);
    }
    public void prepareYear(int year) {
        this.year=year;
        for(Zone z:zones) {
            z.completions=z.movedIn=z.movedOut=z.pricedOut=0;
            double release=z.stock*.12*z.rezoning*response;
            if(release>z.previousCapacityRelease) z.land.changeCapacityBy((int)Math.round(release-z.previousCapacityRelease));
            z.previousCapacityRelease=Math.max(z.previousCapacityRelease,release);
            for(Unit u:Unit.values()) {
                int t=u.ordinal(), stock=z.dwellings[t];
                double v=usableVacant(z,t)/(double)Math.max(1,stock);
                int desired=(int)Math.round(stock*construction.calculateConstructionDemand(v,u,stock)*response);
                int additions=z.land.isThisDwellingTypeAllowed(u)?Math.min(z.land.getDwellingCapacity(),desired):0;
                z.land.changeCapacityBy(-additions);z.dwellings[t]+=additions;z.completions+=additions;
                z.rent[t]*=pricing.getPriceChangeRate(v,u.getStructuralVacancyRate());
            }
        }
        int total=households.stream().mapToInt(h->h.weight).sum(),delta=target-total;
        if(delta<0) throw new IllegalArgumentException("The regional housing experiment needs nonnegative household growth");
        int entrants=(int)Math.ceil(delta/(double)packet);
        int baseTotal=zones.stream().mapToInt(z->z.households).sum();
        for(int i=0;i<entrants;i++) {
            int roll=(int)(draw(households.size(),year,4)*baseTotal), home=0;
            while(home+1<zones.size() && roll>=zones.get(home).households) roll-=zones.get(home++).households;
            create(delta/entrants+(i<delta%entrants?1:0),home,false);
        }
    }
    public Collection<Move> getEventsForCurrentYear(int year) {
        List<Move> events=new ArrayList<>(households.size());
        for(var h:households) events.add(new Move(h));
        return events;
    }
    double income(Household h) {return h.income*Math.pow(1.015,year-2025);}
    public boolean handleEvent(Move event) {
        Household h=event.household();double earnings=income(h);
        if(h.zone>=0) {
            var current=zones.get(h.zone);
            double stress=Math.max(-.15,Math.min(.15,current.rent[h.type]/earnings-.24));
            if(draw(h.id,year,5)>=moves.getMovingProbability(.5,.5-stress)) return false;
        }
        double[] scores=new double[zones.size()*2]; double total=0;
        for(int zi=0;zi<zones.size();zi++) {
            Zone z=zones.get(zi);
            double accessibility=Math.log1p(z.access[h.car?1:0]/100000.);
            double regionWeight=regionChoice.calculateSelectRegionProbability(accessibility+(zi==h.home?.65:0));
            for(int t=0;t<2;t++) {
                int available=usableVacant(z,t);
                if(available<h.weight || z.rent[t]>earnings*.33 || (zi==h.zone && h.type==t)) continue;
                double utility=(t==1?.65:0)-3*z.rent[t]/earnings;
                scores[zi*2+t]=available*regionWeight*dwellingChoice.calculateSelectDwellingProbability(utility);
                total+=scores[zi*2+t];
            }
        }
        if(total==0) {zones.get(h.zone<0?h.home:h.zone).pricedOut+=h.weight;return false;}
        double roll=draw(h.id,year,6)*total;
        int chosen=0;
        for(;chosen<scores.length-1;chosen++) {roll-=scores[chosen];if(roll<0) break;}
        if(h.zone>=0) {var prev=zones.get(h.zone); prev.occupied[h.type]-=h.weight;prev.movedOut+=h.weight;}
        h.zone=chosen/2;h.type=chosen%2;
        var dest=zones.get(h.zone);dest.occupied[h.type]+=h.weight;dest.movedIn+=h.weight;
        return true;
    }
    public void endYear(int year) {}
    public void endSimulation() {}
    void report(int year) {
        int[][] householdGroups=new int[zones.size()][6];
        int[] waiting=new int[zones.size()],overburdened=new int[zones.size()];
        for(var h:households) {
            int zone=h.zone<0?h.home:h.zone;householdGroups[zone][h.group*2+(h.car?1:0)]+=h.weight;
            if(h.zone<0) waiting[zone]+=h.weight;
            else if(zones.get(zone).rent[h.type]>h.income*Math.pow(1.015,year-2025)*.33) overburdened[zone]+=h.weight;
        }
        for(int i=0;i<zones.size();i++) {
            var z=zones.get(i);
            if(z.occupied[0]>z.dwellings[0]||z.occupied[1]>z.dwellings[1]) throw new IllegalStateException("Overfilled "+z.id);
            var row=new StringJoiner("\t");
            row.add("ZONE").add(z.id);
            for(int v:new int[]{z.occupied[0],z.occupied[1],z.dwellings[0],z.dwellings[1],z.land.getDwellingCapacity(),z.completions,z.movedIn,z.movedOut,z.pricedOut,waiting[i],overburdened[i]}) row.add(""+v);
            row.add(""+Math.round(z.rent[0])).add(""+Math.round(z.rent[1]));
            for(int v:householdGroups[i]) row.add(""+v);
            System.out.println(row);
        }
        System.out.println("END\t"+year);System.out.flush();
    }
    public static void main(String[] args) throws Exception {
        var input=new BufferedReader(new InputStreamReader(System.in));
        var m=new KlangHousing(Long.parseLong(args[0]),Double.parseDouble(args[1]),Integer.parseInt(args[2]));
        int count=Integer.parseInt(input.readLine());
        for(int i=0;i<count;i++) m.zones.add(new Zone(input.readLine().split("\t"),m.response));
        SiloUtil.initializeRandomNumber((int)m.seed);
        var engine=new Simulator(new TimeTracker());
        engine.registerEventModel(Move.class,m);engine.setup();m.report(2025);
        String line;
        while((line=input.readLine())!=null && !line.equals("DONE")) {
            String[] year=line.split("\t");m.target=Integer.parseInt(year[1]);
            for(Zone z:m.zones) {String[] v=input.readLine().split("\t");z.access[0]=Double.parseDouble(v[0]);z.access[1]=Double.parseDouble(v[1]);z.rezoning=Double.parseDouble(v[2]);}
            engine.simulate(Integer.parseInt(year[0]));m.report(Integer.parseInt(year[0]));
        }
        engine.endSimulation();
    }
}
