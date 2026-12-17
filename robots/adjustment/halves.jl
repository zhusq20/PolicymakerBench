include("Staffing.jl")
import .Staffing as S

function compare_halves(source, dest)
    open(source,"r") do input
        open(dest,"w") do output
            while !eof(input)
                k=read(input,Int64)
                band=read(input,Float64)
                data=read!(input,Matrix{Float64}(undef,k,4))
                results=Matrix{Float64}(undef,k,4)
                for variable in (false,true), mode in (:dynamic,:no_releases,:refill)
                    policy=S.rule(mode)
                    for j in 1:k
                        n=Int(data[j,1])
                        q,a=data[j,2],data[j,3]
                        d=variable ? data[j,4] : 0.
                        s=S.Payroll(n)
                        census=released=0
                        supply=orders=0.
                        for m in 1:12
                            ordered=q*(m<=6 ? 1+d : 1-d)
                            r=S.step!(s,ordered,a,band,policy)
                            supply+=r.produced
                            orders+=ordered
                            census+=r.staff
                            released+=r.cuts
                        end
                        @assert isapprox(orders/12,q,rtol=1.e-12)
                        results[j,1]=s.regular
                        results[j,2]=census/12
                        results[j,3]=supply/12
                        results[j,4]=released
                    end
                    write(output,results)
                end
            end
        end
    end
end
compare_halves(ARGS...)
