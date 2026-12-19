// Coordinates are fractions of a square radar. No vertical, scope or flash model.
function sightModel(rows,metres) {
 const n=rows.length,grid=new Uint8Array(n*n),half=51.5*Math.PI/180;
 for(let y=0;y<n;y++)for(let i=0;i<rows[y].length;i+=2)
   grid.fill(1,y*n+rows[y][i],y*n+rows[y][i+1]);
 function ray(p,angle,max,smokes){
   const dx=Math.cos(angle),dy=Math.sin(angle);
   for(const smoke of smokes){
     const x=smoke.pos[0]-p[0],y=smoke.pos[1]-p[1],along=x*dx+y*dy;
     const delta=(4/metres)**2-(x*dy-y*dx)**2;
     if(delta>=0&&along+Math.sqrt(delta)>=0)max=Math.min(max,Math.max(0,along-Math.sqrt(delta)));
   }
   const x=p[0]*n,y=p[1]*n;
   for(let i=0;i<max*n;i+=0.75){
     const u=Math.floor(x+i*dx),v=Math.floor(y+i*dy);
     if(u<0||v<0||u>=n||v>=n||!grid[v*n+u])return i/n
   }
   return max
 }
 function within(p,q,smokes){
   const x=q[0]-p[0],y=q[1]-p[1],angle=Math.atan2(y,x),distance=Math.hypot(x,y);
   if(!distance||Math.cos(angle-p[2]*Math.PI/180)<Math.cos(half))return false;
   return ray(p,angle,distance,smokes)>=distance
 }
 return {half,ray,within}
}
