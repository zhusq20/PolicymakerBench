# Controlled illustration of the same plant at different price responses.
include("Staffing.jl")
import .Staffing as S
using Printf

function produce(file)
    open(file,"w") do out
        println(out,"mode,month,price,orders,capacity_per_worker,staff,hours,production,quits,hires,releases,unfilled")
        for mode in (:price_low,:price_high)
            staff = S.Payroll(100)
            policy=S.rule(mode)
            println(out,"$mode,0,1,100,1,100,1,100,0,0,0,0")
            for m in 1:12
                q,a,temp=S.operating(mode,100.,1.25,100.,1.,m,true,100)
                r=S.step!(staff,q,a,.03,policy;support=temp)
                @printf(out,"%s,%d,%.8f,%.8f,%.8f,%d,%.8f,%.8f,%d,%d,%d,%.8f\n",
                    string(mode),m,1/sqrt(1.25),q,a,r.staff,r.hours,r.produced,
                    r.quits,r.hires,r.cuts,r.unfilled)
            end
        end
    end
end
produce(ARGS[1])
