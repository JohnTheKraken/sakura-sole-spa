shader_type spatial;
render_mode blend_mix, depth_draw_opaque, cull_back, diffuse_burley, specular_schlick_ggx, sss_mode_skin;

// Baked 1024x1024 MakeHuman PBR Skin Maps
uniform sampler2D albedo_tex : source_color, filter_linear_mipmap, repeat_disable;
uniform sampler2D roughness_tex : hint_roughness_r, filter_linear_mipmap, repeat_disable;
uniform sampler2D normal_tex : hint_normal, filter_linear_mipmap, repeat_disable;

// Dynamic 256x256 Oil Clearcoat & Rosy Warmth Maps painted live during massage
uniform sampler2D oil_map : hint_default_black, filter_linear, repeat_disable;
uniform sampler2D warmth_map : hint_default_black, filter_linear, repeat_disable;

uniform float normal_scale : hint_range(0.0, 2.0) = 0.68;
uniform float sss_strength : hint_range(0.0, 1.0) = 0.68;
uniform vec3 sss_tint : source_color = vec3(1.0, 0.36, 0.26);
uniform vec3 oil_sheen_tint : source_color = vec3(1.0, 0.96, 0.94);

// Real-time soft-tissue press indentation (in skin mesh local space)
uniform vec3 hit_local = vec3(0.0, 0.0, 0.0);
uniform float press_depth = 0.0;
uniform float press_radius = 0.18;

// Real-time per-toe 3D articulation (5 toes: x=dx, y=dy, z=curl_rad)
uniform vec3 toe_pivots[5];
uniform vec3 toe_stretch[5];

void vertex() {
	// Decode Blender COLOR_0 (`ToeRigCol`): R=(toeIdx+1)/5, G=toe weight, B=fat-pad squishiness
	int toe_idx = int(round(COLOR.r * 5.0)) - 1;
	float toe_w = clamp(COLOR.g, 0.0, 1.0);
	float squish_w = clamp(COLOR.b, 0.22, 1.05);

	vec3 pos = VERTEX;
	vec3 nrm = normalize(NORMAL);

	// 1. Fat-pad-weighted soft-tissue indentation with subtle volume-preserving rim cushion bulge!
	if (press_depth > 0.0002) {
		vec3 d = pos - hit_local;
		float dist2 = dot(d, d);
		float r2 = max(0.0004, press_radius * press_radius);
		if (dist2 < r2 * 2.25) {
			float norm_r2 = dist2 / r2;
			float core_gauss = exp(-norm_r2 * 2.6);
			// Gentle surrounding tissue displacement rim around the thumb depression
			float rim_bulge = exp(-pow(sqrt(norm_r2) - 0.92, 2.0) * 6.5) * 0.16;
			float disp = (-core_gauss + rim_bulge) * press_depth * squish_w;
			pos += nrm * disp;
		}
	}

	// 2. Per-toe 3D articulation (individual toe stretch + MTP curl/uncurl)
	if (toe_idx >= 0 && toe_idx < 5 && toe_w > 0.015) {
		vec3 st = toe_stretch[toe_idx];
		vec3 piv = toe_pivots[toe_idx];
		float curl = st.z * toe_w;
		if (abs(curl) > 0.0005) {
			vec3 rel = pos - piv;
			float ca = cos(curl);
			float sa = sin(curl);
			// Rotate toe around lateral X-axis at MTP joint (+curl flexes toe plantarward -Z)
			float ny = rel.y * ca + rel.z * sa;
			float nz = -rel.y * sa + rel.z * ca;
			pos = vec3(pos.x, piv.y + ny, piv.z + nz);
			float nny = nrm.y * ca + nrm.z * sa;
			float nnz = -nrm.y * sa + nrm.z * ca;
			nrm = normalize(vec3(nrm.x, nny, nnz));
		}
		pos.x += st.x * toe_w;
		pos.z -= st.y * toe_w;
	}

	VERTEX = pos;
	NORMAL = nrm;
}

void fragment() {
	vec3 base_col = texture(albedo_tex, UV).rgb;
	// glTF 2.0 stores Roughness in the Green channel (0.05 manicured gel nails vs 0.36..0.56 silky skin)
	float base_rough = texture(roughness_tex, UV).g;
	float nail_mask = 1.0 - smoothstep(0.09, 0.24, base_rough);
	float skin_mask = 1.0 - nail_mask;

	// Dynamic 256x256 Oil Clearcoat & Warmth are painted onto clean split Sole/Top UV2
	float oil = texture(oil_map, UV2).r * skin_mask;
	vec3 warm = texture(warmth_map, UV2).rgb * skin_mask;
	float warm_amt = clamp(max(warm.r, max(warm.g, warm.b)), 0.0, 1.0);

	// Oxygenated rosy warmth bloom from kneading & Mt. Fuji basalt stones
	vec3 flushed = mix(base_col, base_col * vec3(1.06, 0.86, 0.84) + warm * 0.22, warm_amt * 0.58);
	// Subtle hydrated luminosity under aromatic camellia oil
	ALBEDO = mix(flushed, flushed * 0.96 + oil_sheen_tint * 0.04, oil * 0.35);

	METALLIC = 0.0;
	float skin_spec = mix(0.42, 0.66, oil);
	SPECULAR = mix(skin_spec, 0.78, nail_mask);

	float skin_rough = clamp(mix(base_rough, 0.13, oil * 0.86), 0.11, 0.68);
	ROUGHNESS = mix(skin_rough, 0.045, nail_mask);

	// Glossy mirror-like gel clearcoat on manicured sculpted nails + live aromatic oil clearcoat on skin!
	CLEARCOAT = clamp(max(oil * 0.96, nail_mask * 1.0), 0.0, 1.0);
	CLEARCOAT_ROUGHNESS = mix(mix(0.24, 0.08, oil), 0.028, nail_mask);

	NORMAL_MAP = texture(normal_tex, UV).rgb;
	NORMAL_MAP_DEPTH = mix(normal_scale * 0.82, normal_scale * 0.28, nail_mask);

	// True Godot 4 Forward+ Screen-Space Subsurface Scattering (sss_mode_skin) on dermal skin!
	SSS_STRENGTH = sss_strength * 0.78 * mix(1.0, 0.10, nail_mask);
	SSS_TRANSMITTANCE_COLOR = vec4(sss_tint, 1.0);
	SSS_TRANSMITTANCE_DEPTH = 0.24;
	SSS_TRANSMITTANCE_BOOST = 0.08 * skin_mask;

	// Soft Anime-CG velvety dermal Fresnel peach translucency along grazing skin edges (FF7R / Stellar Blade feel!)
	float ndotv = clamp(dot(normalize(NORMAL), normalize(VIEW)), 0.0, 1.0);
	float peach_fresnel = pow(1.0 - ndotv, 3.2) * skin_mask;
	vec3 dermal_sheen = base_col * vec3(1.08, 0.78, 0.72) * peach_fresnel * 0.065;

	// Subtle basalt warmth emission + living dermal edge glow
	EMISSION = warm * 0.16 + dermal_sheen;
}
