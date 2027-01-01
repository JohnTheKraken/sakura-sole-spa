shader_type spatial;
render_mode blend_mix, depth_draw_opaque, cull_back, diffuse_burley, specular_schlick_ggx;

uniform sampler2D albedo_tex : source_color, filter_linear_mipmap, repeat_disable;
uniform vec3 toe_pivots[5];
uniform vec3 toe_stretch[5];

void vertex() {
	int toe_idx = int(round(COLOR.r * 5.0)) - 1;
	float toe_w = clamp(COLOR.g, 0.0, 1.0);

	vec3 pos = VERTEX;
	vec3 nrm = normalize(NORMAL);

	// Articulate each 3D gel toenail in exact mathematical lockstep with its host MakeHuman toe!
	if (toe_idx >= 0 && toe_idx < 5 && toe_w > 0.015) {
		vec3 st = toe_stretch[toe_idx];
		vec3 piv = toe_pivots[toe_idx];
		float curl = st.z * toe_w;
		if (abs(curl) > 0.0005) {
			vec3 rel = pos - piv;
			float ca = cos(curl);
			float sa = sin(curl);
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
	ALBEDO = texture(albedo_tex, UV).rgb;
	METALLIC = 0.02;
	SPECULAR = 0.85;
	ROUGHNESS = 0.09;
	CLEARCOAT = 1.0;
	CLEARCOAT_ROUGHNESS = 0.04;
}
