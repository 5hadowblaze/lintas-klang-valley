// Image space can exaggerate parallel viaducts. Grade classification only uses
// nearby OSM ways, rejecting unmatched geometry. Heights are schematic.
export function railIndex(data){
  const cell=.002;
  const buckets=new Map();
  for(const f of data.features){
    const coords=f.geometry.coordinates;
    for(let i=1;i<coords.length;i++){
      const a=coords[i-1],b=coords[i];
      const seg={a,b,structure:f.properties.structure,id:f.properties.id};
      const range=0.00028;
      for(let x=Math.floor((Math.min(a[0],b[0])-range)/cell);x<=Math.floor((Math.max(a[0],b[0])+range)/cell);x++){
        for(let y=Math.floor((Math.min(a[1],b[1])-range)/cell);y<=Math.floor((Math.max(a[1],b[1])+range)/cell);y++){
          const key=x+','+y;if(!buckets.has(key))buckets.set(key,[]);buckets.get(key).push(seg);
        }
      }
    }
  }
  return function grade(point,heading){
    const candidates=buckets.get(Math.floor(point[0]/cell)+','+Math.floor(point[1]/cell))||[];
    let closest=null,error=0.000225**2;
    for(const s of candidates){
      const dx=s.b[0]-s.a[0],dy=s.b[1]-s.a[1];
      // Large-angle crossings on a different track must retain their own grade.
      if(Math.abs(Math.cos(Math.atan2(dx,dy)-heading))<.72)continue;
      const t=Math.max(0,Math.min(1,((point[0]-s.a[0])*dx+(point[1]-s.a[1])*dy)/(dx*dx+dy*dy||1)));
      const dist=(s.a[0]+t*dx-point[0])**2+(s.a[1]+t*dy-point[1])**2;
      if(dist<error){closest=s;error=dist;}
    }
    return closest;
  };
}
