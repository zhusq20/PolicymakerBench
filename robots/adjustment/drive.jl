include("Staffing.jl")
import .Staffing as S

function replay(source,dest)
    open(source,"r") do input
        open(dest,"w") do output
            while !eof(input)
                size,years,closing,event = read!(input,Vector{Int64}(undef,4))
                band = read(input,Float64)
                raw = read!(input, Matrix{Float64}(undef,size,9))
                result = Matrix{Float64}(undef,size,13)
                for mode in S.variants
                    config = S.rule(mode)
                    for j in 1:size
                        years_in = ((raw[j,2],raw[j,3],raw[j,4],raw[j,5]),
                                    (raw[j,6],raw[j,7],raw[j,8],raw[j,9]))
                        v=S.runpath(Int(raw[j,1]),years,band,closing==1,event==1,mode,config,years_in)
                        for k in 1:13
                            result[j,k]=v[k]
                        end
                    end
                    write(output,result)
                end
            end
        end
    end
end
replay(ARGS...)
