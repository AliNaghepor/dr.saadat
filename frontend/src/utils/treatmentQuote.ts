/** Mirror the treatment endpoint's whole-Rial ceiling for the pre-save estimate. */
export function quoteTreatment(gross:number, basis:number, franchisePercent:string|number, remainingCap:number) {
  const bps=Math.round(Number(franchisePercent)*100);
  if(![gross,basis,remainingCap,bps].every(Number.isSafeInteger)||
    gross<0||basis<0||basis>gross||remainingCap<0||bps<0||bps>10000) return null;
  const franchise=Number((BigInt(basis)*BigInt(bps)+9999n)/10000n);
  const insurance=Math.min(basis-franchise,remainingCap);
  return {franchise,insurance,patient:gross-insurance};
}
