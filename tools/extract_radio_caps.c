/* Development-time extractor, compiled against the bundled Hamlib 4.7.2 source.
 * No serial port is opened. The GUI consumes the resulting JSON, never C offsets.
 * cc -I HAMLIB/include extract_radio_caps.c -L HAMLIB/src/.libs -lhamlib -o extract-caps
 */
#include <stdio.h>
#include <hamlib/rig.h>
#include <hamlib/riglist.h>
struct model {const char *name;int id;} models[]={
{"IC-705",RIG_MODEL_IC705},{"IC-7100",RIG_MODEL_IC7100},{"IC-7200",RIG_MODEL_IC7200},{"IC-7300",RIG_MODEL_IC7300},{"IC-7300MK2",RIG_MODEL_IC7300MK2},{"IC-7410",RIG_MODEL_IC7410},{"IC-7600",RIG_MODEL_IC7600},{"IC-7610",RIG_MODEL_IC7610},{"IC-7760",RIG_MODEL_IC7760},{"IC-7851",RIG_MODEL_IC785x},{"IC-905",RIG_MODEL_IC905},{"IC-9100",RIG_MODEL_IC9100},{"IC-9700",RIG_MODEL_IC9700},
{"FT-710",RIG_MODEL_FT710},{"FT-891",RIG_MODEL_FT891},{"FT-991",RIG_MODEL_FT991},{"FT-991A",RIG_MODEL_FT991},{"FTDX10",RIG_MODEL_FTDX10},{"FTDX101D",RIG_MODEL_FTDX101D},{"FTDX101MP",RIG_MODEL_FTDX101MP},{"FTDX3000",RIG_MODEL_FTDX3000},{"FTX-1 Field",RIG_MODEL_FTX1},{"FTX-1 Optima",RIG_MODEL_FTX1},{"TS-590SG",RIG_MODEL_TS590SG},{"TS-890S",RIG_MODEL_TS890S},{"TS-990S",RIG_MODEL_TS990S}};
void ints(const int *values,int n){printf("[");for(int i=0;i<n && values[i];i++)printf("%s%d",i?",":"",values[i]);printf("]");}
void cal(cal_table_float_t t){printf("[");for(int i=0;i<t.size;i++)printf("%s[%d,%.5g]",i?",":"",t.table[i].raw,t.table[i].val);printf("]");}
void names(setting_t values,int func){int first=1;printf("[");for(int i=0;i<64;i++){setting_t bit=((setting_t)1)<<i;if(values&bit){const char *s=func?rig_strfunc(bit):rig_strlevel(bit);if(s && *s){printf("%s\"%s\"",first?"":",",s);first=0;}}}printf("]");}
int main(void){rig_set_debug(RIG_DEBUG_NONE);rig_load_all_backends();printf("{");for(int j=0;j<sizeof(models)/sizeof(models[0]);j++){
RIG *r=rig_init(models[j].id);if(!r)return 2;const struct rig_caps *c=r->caps;
printf("%s\"%s\":{\"id\":%d,\"preamp\":",j?",":"",models[j].name,models[j].id);ints(c->preamp,HAMLIB_MAXDBLSTSIZ);printf(",\"attenuator\":");ints(c->attenuator,HAMLIB_MAXDBLSTSIZ);
printf(",\"agc\":[");for(int i=0;i<HAMLIB_MAX_AGC_LEVELS;i++){if(i>0 && c->agc_levels[i]==0)break;if(c->agc_level_count==0 && i==0 && c->agc_levels[0]==0)break;printf("%s%d",i?",":"",c->agc_levels[i]);}printf("]");
printf(",\"get_levels\":");names(c->has_get_level,0);printf(",\"set_levels\":");names(c->has_set_level,0);printf(",\"get_funcs\":");names(c->has_get_func,1);printf(",\"set_funcs\":");names(c->has_set_func,1);
printf(",\"max_rit\":%ld,\"max_xit\":%ld,\"cw_pitch\":[%d,%d]",(long)c->max_rit,(long)c->max_xit,c->level_gran[rig_setting2idx(RIG_LEVEL_CWPITCH)].min.i,c->level_gran[rig_setting2idx(RIG_LEVEL_CWPITCH)].max.i);
printf(",\"tx_ranges\":[");freq_range_t *lists[]={(freq_range_t*)c->tx_range_list1,(freq_range_t*)c->tx_range_list2};int first=1;for(int n=0;n<2;n++)for(int i=0;i<HAMLIB_FRQRANGESIZ && lists[n][i].endf;i++){freq_range_t x=lists[n][i];printf("%s[%.0f,%.0f,%g]",first?"":",",x.startf,x.endf,x.high_power/1000.);first=0;}printf("]");
printf(",\"antennas\":[");ant_t ants=0;for(int n=0;n<2;n++)for(int i=0;i<HAMLIB_FRQRANGESIZ && lists[n][i].endf;i++)ants|=lists[n][i].ant;first=1;for(int i=0;i<8;i++)if(ants&((ant_t)1<<i)){printf("%s%d",first?"":",",i+1);first=0;}printf("]");printf(",\"modes\":[");rmode_t all_modes=0;for(int n=0;n<2;n++)for(int i=0;i<HAMLIB_FRQRANGESIZ && lists[n][i].endf;i++)all_modes|=lists[n][i].modes;first=1;for(int i=0;i<64;i++){rmode_t bit=((rmode_t)1)<<i;if(all_modes&bit){printf("%s\"%s\"",first?"":",",rig_strrmode(bit));first=0;}}printf("]");printf(",\"str_cal\":[");for(int i=0;i<c->str_cal.size;i++)printf("%s[%d,%d]",i?",":"",c->str_cal.table[i].raw,c->str_cal.table[i].val);printf("]");printf(",\"swr_cal\":");cal(c->swr_cal);printf(",\"alc_cal\":");cal(c->alc_cal);printf(",\"power_cal\":");cal(c->rfpower_meter_cal);
printf(",\"tune\":%s,\"antenna\":%s}",(c->vfo_ops&RIG_OP_TUNE)?"true":"false",(c->set_ant && c->get_ant)?"true":"false");rig_cleanup(r);
}printf("}\n");return 0;}
