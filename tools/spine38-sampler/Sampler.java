package com.esotericsoftware.spine;

import java.io.PrintStream;
import java.lang.reflect.Field;

import com.badlogic.gdx.files.FileHandle;
import com.badlogic.gdx.graphics.g2d.TextureAtlas;
import com.badlogic.gdx.utils.Array;
import com.esotericsoftware.spine.Animation.MixBlend;
import com.esotericsoftware.spine.Animation.MixDirection;
import com.esotericsoftware.spine.Animation.Timeline;
import com.esotericsoftware.spine.attachments.AttachmentLoader;
import com.esotericsoftware.spine.attachments.MeshAttachment;
import com.esotericsoftware.spine.attachments.RegionAttachment;

/** Lives in the runtime package because the shrunk Viewer jar dropped most public getters.
 * Samples bone world transforms with the official spine-libgdx 3.8 runtime inside skeletonViewer-3.8.99.jar.
 * Usage: java -cp "viewer.jar;spine38-sampler.jar" com.esotericsoftware.spine.Sampler character.json 60 [-]  (headless: no GL, no textures).
 * With "-", stdin lists exact sample times per animation, one line each: name TAB t1 t2 ...; listed animations use those times instead of the 1/fps grid. */
public class Sampler {
	public static void main (String[] args) throws Exception {
		float fps = Float.parseFloat(args[1]);
		java.util.HashMap<String, float[]> given = new java.util.HashMap<String, float[]>();
		if (args.length > 2 && args[2].equals("-")) {
			java.io.BufferedReader in = new java.io.BufferedReader(new java.io.InputStreamReader(System.in, "UTF-8"));
			for (String line; (line = in.readLine()) != null;) {
				int tab = line.lastIndexOf('\t');
				if (tab < 0) continue;
				String[] parts = line.substring(tab + 1).trim().split(" +");
				float[] ts = new float[parts.length];
				for (int i = 0; i < parts.length; i++)
					ts[i] = Float.parseFloat(parts[i]);
				given.put(line.substring(0, tab), ts);
			}
		}
		SkeletonJson json = new SkeletonJson(new TextureAtlas());
		// The Viewer jar is shrunk: only the TextureAtlas constructor survives, so swap the loader in (no textures needed).
		Field loader = SkeletonJson.class.getDeclaredField("attachmentLoader");
		loader.setAccessible(true);
		loader.set(json, new AttachmentLoader() {
			public RegionAttachment newRegionAttachment (Skin skin, String name, String path) { return new RegionAttachment(name); }
			public MeshAttachment newMeshAttachment (Skin skin, String name, String path) { return new MeshAttachment(name); }
			// Other types are not written by our exporter; SkeletonJson drops null.
			public com.esotericsoftware.spine.attachments.BoundingBoxAttachment newBoundingBoxAttachment (Skin skin, String name) { return null; }
			public com.esotericsoftware.spine.attachments.ClippingAttachment newClippingAttachment (Skin skin, String name) { return null; }
			public com.esotericsoftware.spine.attachments.PathAttachment newPathAttachment (Skin skin, String name) { return null; }
			public com.esotericsoftware.spine.attachments.PointAttachment newPointAttachment (Skin skin, String name) { return null; }
		});
		SkeletonData data = json.readSkeletonData(new FileHandle(args[0]));
		Skeleton skeleton = new Skeleton(data);

		StringBuilder out = new StringBuilder(1 << 20);
		out.append("{\"spine\":").append(str(data.version)).append(",\"bones\":[");
		Array<BoneData> bones = data.bones;
		for (int i = 0; i < bones.size; i++) {
			BoneData b = bones.get(i);
			if (i > 0) out.append(',');
			out.append(str(b.name));
		}
		out.append("],\"setup\":[");
		for (int i = 0; i < bones.size; i++) {
			BoneData b = bones.get(i);
			if (i > 0) out.append(',');
			out.append("{\"name\":").append(str(b.name)).append(",\"parent\":")
				.append(b.parent == null ? "null" : str(b.parent.name)).append(",\"x\":").append(b.x)
				.append(",\"y\":").append(b.y).append(",\"rotation\":").append(b.rotation).append(",\"scaleX\":")
				.append(b.scaleX).append(",\"scaleY\":").append(b.scaleY).append(",\"shearX\":").append(b.shearX)
				.append(",\"shearY\":").append(b.shearY).append(",\"transform\":").append(str(b.transformMode.name()))
				.append('}');
		}
		out.append("],\"slots\":[");
		Array<SlotData> slots = data.slots;
		for (int i = 0; i < slots.size; i++) {
			SlotData s = slots.get(i);
			if (i > 0) out.append(',');
			out.append("{\"name\":").append(str(s.name)).append(",\"bone\":").append(str(s.boneData.name))
				.append(",\"attachment\":").append(s.attachmentName == null ? "null" : str(s.attachmentName)).append('}');
		}
		// Mesh attachments: counts, setup-pose world vertices, and per animation the number of triangles whose signed area flips vs setup.
		skeleton.setToSetupPose();
		skeleton.updateWorldTransform();
		Array<Slot> meshSlots = new Array<Slot>();
		java.util.ArrayList<float[]> setupArea = new java.util.ArrayList<float[]>();
		for (Slot slot : skeleton.getSlots())
			if (slot.attachment instanceof MeshAttachment) {
				meshSlots.add(slot);
				setupArea.add(areas(slot));
			}
		int[][] flips = new int[meshSlots.size][data.animations.size];
		out.append("],\"animations\":{");
		Array<Animation> animations = data.animations;
		for (int a = 0; a < animations.size; a++) {
			Animation animation = animations.get(a);
			// Animation.apply is stripped from the Viewer jar; it only loops over the timelines, as done here.
			Array<Timeline> timelines = animation.timelines;
			float duration = animation.duration;
			int count = (int)Math.floor(duration * fps + 1e-4);
			float[] ts = given.get(animation.name);
			if (ts == null) {
				int n = count + 1 + (Math.abs(count / fps - duration) < 1e-6f ? 0 : 1);
				ts = new float[n];
				for (int f = 0; f < n; f++)
					ts[f] = f <= count ? f / fps : duration; // every 1/fps step, plus the exact end
			}
			if (a > 0) out.append(',');
			out.append(str(animation.name)).append(":{\"duration\":").append(duration).append(",\"times\":[");
			StringBuilder frames = new StringBuilder();
			for (int f = 0; f < ts.length; f++) {
				float t = ts[f];
				if (f > 0) {
					out.append(',');
					frames.append(',');
				}
				out.append(t);
				skeleton.setToSetupPose();
				for (int i = 0; i < timelines.size; i++)
					timelines.get(i).apply(skeleton, t, t, null, 1, MixBlend.setup, MixDirection.in);
				skeleton.updateWorldTransform();
				for (int m = 0; m < meshSlots.size; m++) {
					if (!(meshSlots.get(m).attachment instanceof MeshAttachment)) continue;
					float[] now = areas(meshSlots.get(m)), setup = setupArea.get(m);
					for (int k = 0; k < now.length; k++)
						if (now[k] * setup[k] < 0) flips[m][a]++;
				}
				frames.append('[');
				Array<Bone> pose = skeleton.getBones();
				for (int i = 0; i < pose.size; i++) {
					Bone b = pose.get(i);
					if (i > 0) frames.append(',');
					frames.append('[').append(b.getWorldX()).append(',').append(b.getWorldY()).append(',').append(b.getA())
						.append(',').append(b.getB()).append(',').append(b.getC()).append(',').append(b.getD()).append(']');
				}
				frames.append(']');
			}
			out.append("],\"frames\":[").append(frames).append("]}");
		}
		out.append("},\"meshes\":[");
		skeleton.setToSetupPose();
		skeleton.updateWorldTransform();
		for (int m = 0; m < meshSlots.size; m++) {
			Slot slot = meshSlots.get(m);
			MeshAttachment mesh = (MeshAttachment)slot.attachment;
			float[] world = new float[mesh.getWorldVerticesLength()];
			mesh.computeWorldVertices(slot, 0, world.length, world, 0, 2);
			if (m > 0) out.append(',');
			out.append("{\"slot\":").append(str(slot.getData().name))
				.append(",\"vertices\":").append(world.length / 2).append(",\"triangles\":").append(mesh.getTriangles().length / 3)
				.append(",\"hull\":").append(mesh.getHullLength() / 2).append(",\"weighted\":").append(mesh.getBones() != null)
				.append(",\"max_index\":").append(maxIndex(mesh.getTriangles())).append(",\"setup\":[");
			for (int k = 0; k < world.length; k++) {
				if (k > 0) out.append(',');
				out.append(world[k]);
			}
			out.append("],\"flips\":{");
			for (int a = 0; a < animations.size; a++) {
				if (a > 0) out.append(',');
				out.append(str(animations.get(a).name)).append(':').append(flips[m][a]);
			}
			out.append("}}");
		}
		out.append("]}");
		PrintStream ps = new PrintStream(System.out, false, "UTF-8");
		ps.println(out);
		ps.flush();
	}

	/** Signed area of each triangle of the slot's mesh in world space. */
	static float[] areas (Slot slot) {
		MeshAttachment mesh = (MeshAttachment)slot.attachment;
		float[] w = new float[mesh.getWorldVerticesLength()];
		mesh.computeWorldVertices(slot, 0, w.length, w, 0, 2);
		short[] t = mesh.getTriangles();
		float[] out = new float[t.length / 3];
		for (int i = 0; i < out.length; i++) {
			int a = (t[i * 3] & 0xffff) * 2, b = (t[i * 3 + 1] & 0xffff) * 2, c = (t[i * 3 + 2] & 0xffff) * 2;
			out[i] = (w[b] - w[a]) * (w[c + 1] - w[a + 1]) - (w[b + 1] - w[a + 1]) * (w[c] - w[a]);
		}
		return out;
	}

	/** Largest vertex index as the runtime stored it (short): a negative value means the index overflowed. */
	static int maxIndex (short[] t) {
		int max = Integer.MIN_VALUE;
		for (short s : t)
			max = Math.max(max, s);
		return max;
	}

	static String str (String s) {
		StringBuilder b = new StringBuilder("\"");
		for (char c : s.toCharArray()) {
			if (c == '"' || c == '\\') b.append('\\').append(c);
			else if (c < 0x20) b.append(String.format("\\u%04x", (int)c));
			else b.append(c);
		}
		return b.append('"').toString();
	}
}
