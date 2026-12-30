function initRound(){
 if(!D.rounds){
  $('roundIntro').innerHTML='<p class="caution">Internal layout check. The price study has not been opened.</p>';
  return;
 }
 if(!D.rounds.available){
  $('roundIntro').innerHTML='<p class="caution">Missing observations prevent this comparison. No gap was filled with a later price.</p>';
  return;
 }
 initReleased();
}
