function initRound(){
 if(!D.rounds){
  $('roundIntro').innerHTML='<p class="caution">Awaiting the six complete price windows. These rules were fixed before 20:00 UTC on 28 December 2026. This saved preview contains no results from the new comparison.</p>';
  return;
 }
 if(!D.rounds.available){
  $('roundIntro').innerHTML='<p class="caution">Missing observations prevent this comparison. No gap was filled with a later price.</p>';
  return;
 }
 initReleased();
}
