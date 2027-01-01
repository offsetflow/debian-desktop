#version 330

in vec2 texcoord;
uniform sampler2D tex;
vec4 default_post_processing(vec4 c);

vec4 window_shader() {
    vec4 pixel = texture(tex, texcoord / vec2(textureSize(tex, 0)));
    // The dark sidebar and conversation use #161616 through #181818.
    // Fade the effect out at nearby shades, keeping text and controls opaque.
    vec3 delta = abs(pixel.rgb * 255.0 - vec3(23.0));
    float distance = max(delta.r, max(delta.g, delta.b));
    float background = 1.0 - smoothstep(1.0, 8.0, distance);
    // Lumen blends premultiplied colors.
    return default_post_processing(pixel * (1.0 - 0.20 * background));
}
