\l q/config.q
/ Define the table, then restore the saved snapshot when present.
\l q/schema.q
if[`trades in key hsym `$.cfg.runtime`data;trades:get .cfg.path["trades"]];

/ Load the database update interface.
\l q/updates.q