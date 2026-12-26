import {ShieldCheck} from "lucide-react";
import type {ReactNode} from "react";
export function OrderShell({children}:{children:ReactNode}){
 return <main className="page-width py-7 sm:py-12"><div className="mb-5 flex items-center gap-2 text-xs font-bold text-muted-foreground"><ShieldCheck size={16}/> Simulated order · No payment collected</div>{children}</main>
}
