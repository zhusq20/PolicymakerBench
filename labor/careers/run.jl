include("../simulate.jl")

function career_paths(file; paths=64, quarters=24)
    data = load_us(file)
    history = filter(r->r.month<="2024-12",L.panel())
    train = filter(r->r.month<="2014-12",history)
    rule = L.local_rule(L.fit(train),history)
    slope = L.duration_fit(train)
    shares = last(L.cohorts(history,slope))
    spec = L.career_rule()
    origin = last(history)
    buffer = origin.V/origin.E
    open(joinpath(@__DIR__,"results","paths.csv"),"w") do io
        println(io,"mode,seed,q,events,moves,loss20,moved_loss20,gap6,gap6_loss20,ur,vr,lfpr,gdp_ratio,wage_ratio,max_gap")
        for mode in ("flexible","posted"), seed in 271829:271828+paths
            Random.seed!(seed)
            b = B.Model(deepcopy(data["parameters"]),deepcopy(data["initial_conditions"]))
            c = L.Careers(b,spec,seed+300000; constrained=mode=="posted")
            m = L.Economy(b,rule,seed+100000; lag_v=round(Int,buffer*sum(b.firms.N_i)),
                          buffer,net=true,slope,careers=c)
            L.set_initial_spells!(m.market,shares,seed+200000)
            for q in 1:quarters
                empty!(c.events)
                B.run!(m,1;parallel=false)
                gap = check_accounts(m)
                e,u,n = L.stocks(m.market.job)
                v = m.market.lag_v
                events = c.events
                @assert all(a->a.old>0 && a.new>0 && a.months>=1 && a.origin in 1:22 &&
                            a.dest in 1:22 && isapprox(a.new/a.old,a.ratio),events)
                @assert all(isfinite,c.contract)
                moved = filter(a->a.origin!=a.dest,events)
                long = filter(a->a.months>=6,events)
                loss(x) = count(a->a.ratio<=.8,x)
                d = m.data
                println(io,join((mode,seed,q,length(events),length(moved),loss(events),
                      loss(moved),length(long),loss(long),100u/(e+u),100v/(e+v),100(e+u)/(e+u+n),
                      d.real_gdp[end]/d.real_gdp[1],d.wages[end]/d.wages[1],gap),','))
            end
        end
    end
end
abspath(PROGRAM_FILE) == (@__FILE__) && career_paths(ARGS[1])
