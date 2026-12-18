/* See LICENSE file for copyright and license details. */
/* Default settings; can be overriden by command line. */

static int topbar = 1;                      /* -b option; if 0, dmenu appears at bottom */
static int centered = 1;                    /* -c option; center dmenu on the target monitor */
static int fuzzy = 1;                       /* -F option; if 0, disable fuzzy matching */
static const unsigned int alpha = 0xb8;     /* frosted background opacity */
static const unsigned int menu_width = 680; /* centered menu width */
/* -fn option overrides fonts[0]; default X11 font or font set */
static const char *fonts[] = {
	"JetBrains Mono:size=11",
	"Noto Sans CJK SC:size=11",
	"FontAwesome:size=11"
};
static const char *prompt      = NULL;      /* -p  option; prompt to the left of input field */
static const char *colors[SchemeLast][2] = {
	/*                   fg         bg       */
	[SchemeNorm]          = { "#e6edf3", "#192c40" },
	[SchemeSel]           = { "#edf7f8", "#154d84" },
	[SchemeNormHighlight] = { "#86cdff", "#192c40" },
	[SchemeSelHighlight]  = { "#ffffff", "#154d84" },
	[SchemeInput]         = { "#edf4f6", "#233d58" },
	[SchemeOut]           = { "#edf4f6", "#324955" },
	[SchemeAccent]        = { "#0A84FF", "#192c40" },
	[SchemeBorder]        = { "#446485", "#192c40" },
};
static const unsigned int alphas[SchemeLast][2] = {
	[SchemeNorm]          = { OPAQUE, alpha },
	[SchemeSel]           = { OPAQUE, 0xd8 },
	[SchemeNormHighlight] = { OPAQUE, alpha },
	[SchemeSelHighlight]  = { OPAQUE, 0xd8 },
	[SchemeInput]         = { OPAQUE, 0xc8 },
	[SchemeOut]           = { OPAQUE, alpha },
	[SchemeAccent]        = { OPAQUE, OPAQUE },
	[SchemeBorder]        = { OPAQUE, OPAQUE },
};
/* -l option; if nonzero, dmenu uses vertical list with given number of lines */
static unsigned int lines      = 8;
/* -h option; minimum height of a menu line */
static unsigned int lineheight = 34;
static unsigned int min_lineheight = 8;
/* Window border; a nonzero width lets Picom apply rounded corners. */
static unsigned int border_width = 1;

/*
 * Characters not considered part of a word while deleting words
 * for example: " /?\"&[]"
 */
static const char worddelimiters[] = " ";
