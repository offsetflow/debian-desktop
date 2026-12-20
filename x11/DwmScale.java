import java.lang.classfile.ClassFile;
import java.lang.classfile.ClassTransform;
import java.lang.classfile.CodeModel;
import java.lang.constant.ClassDesc;
import java.lang.constant.MethodTypeDesc;
import java.lang.instrument.ClassFileTransformer;
import java.lang.instrument.Instrumentation;
import java.security.ProtectionDomain;

import static java.lang.constant.ConstantDescs.CD_int;

/**
 * Supply JBR 25 with the missing X11 monitor scale. JBR already handles
 * per-device transforms on window moves and calls getNativeScale() again
 * when RandR changes. Do not initialize AWT before the IDE is ready.
 */
public final class DwmScale implements ClassFileTransformer {
    private final int shortEdge;
    private final int longEdge;

    private DwmScale(int shortEdge, int longEdge) {
        this.shortEdge = shortEdge;
        this.longEdge = longEdge;
    }

    public static void premain(String args, Instrumentation instrumentation) {
        if (Runtime.version().feature() == 25 && System.getProperty("sun.java2d.uiScale") == null
                && System.getProperty("ide.ui.scale") == null) {
            // Old user VM options can still name this jar without any parameters.
            if (args == null || !args.matches("[1-9][0-9]{0,3},[1-9][0-9]{0,3}")) return;
            String[] limits = args.split(",");
            instrumentation.addTransformer(new DwmScale(Integer.parseInt(limits[0]),
                                                      Integer.parseInt(limits[1])));
        }
    }

    @Override
    public byte[] transform(ClassLoader loader, String name, Class<?> redef,
                            ProtectionDomain domain, byte[] bytes) {
        if (loader != null || !"sun/awt/X11GraphicsDevice".equals(name)) return null;
        var file = ClassFile.of();
        var model = file.parse(bytes);
        var device = model.thisClass().asSymbol();
        var rect = ClassDesc.of("java.awt.Rectangle");
        var bounds = MethodTypeDesc.of(rect, CD_int);
        var screen = MethodTypeDesc.of(CD_int);
        if (model.methods().stream().noneMatch(m -> m.methodName().equalsString("pGetBounds")
                && m.methodTypeSymbol().equals(bounds))
                || model.methods().stream().noneMatch(m -> m.methodName().equalsString("getScreen")
                && m.methodTypeSymbol().equals(screen))) return null;

        // Only replace the scale lookup in memory. Use raw bounds here:
        // the public GraphicsConfiguration bounds already include the scale.
        return file.transformClass(model, ClassTransform.transformingMethods(
            m -> m.methodName().equalsString("getNativeScale") && m.methodType().equalsString("()D"),
            (builder, element) -> {
                if (!(element instanceof CodeModel)) {
                    builder.with(element);
                    return;
                }
                builder.withCode(c -> {
                    var normal = c.newLabel();
                    c.aload(0).aload(0).invokevirtual(device, "getScreen", screen)
                        .invokevirtual(device, "pGetBounds", bounds).astore(1);
                    for (String op : new String[]{"min", "max"}) {
                        c.aload(1).getfield(rect, "width", CD_int)
                            .aload(1).getfield(rect, "height", CD_int)
                            .invokestatic(ClassDesc.of("java.lang.Math"), op,
                                          MethodTypeDesc.of(CD_int, CD_int, CD_int))
                            .sipush(op.equals("min") ? shortEdge : longEdge).if_icmplt(normal);
                    }
                    c.ldc(2.0).dreturn().labelBinding(normal).dconst_1().dreturn();
                });
            }));
    }
}
