/* The panel reads dwm state. Only dwm may mutate the client order. */
#pragma once

#define DWM_CLIENT_INFO "_DWM_LUMEN_CLIENT_V1"
#define DWM_SWAP "_DWM_LUMEN_SWAP_V1"
/* Root WINDOW[]: Polybar windows on monitors using the floating layout. */
#define DWM_FLOAT_BARS "_DWM_LUMEN_FLOAT_BARS"

/* CARDINAL[6]: selected desktop, tags, tiled, hidden, last x, last y. */
#define DWM_INFO_WORDS 6
