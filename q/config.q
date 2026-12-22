/ Resolve once, even when multiple storage modules load this file.
if[not `runtime in key `.cfg;
    .cfg.runtime:.j.k first system "python3 -m config q"];
.cfg.path:{[suffix]hsym `$.cfg.runtime[`data],"/",suffix};
.cfg.endpoint:{[service]hsym `$.cfg.runtime service};
