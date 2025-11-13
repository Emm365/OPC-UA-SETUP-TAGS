import os
import datetime
import threading
import time
import tkinter as tk
from tkinter import messagebox
from opcua import Server
from pymodbus.client.sync import ModbusSerialClient
from PIL import Image, ImageTk

# ---------------- Variables globales ----------------
sistema_activo = False
tags_config = []

# ---------------- Función principal ----------------
def iniciar_sistema():
    global sistema_activo

    try:
        bloquear_campos(True)
        sistema_activo = True
        estado_var.set("🟢 Sistema corriendo")

        # --- Obtener configuración desde GUI ---
        port = str(port_entry.get()).strip()
        baudrate = int(baudrate_entry.get())
        parity = str(parity_var.get()).strip()
        stopbits = int(stopbits_entry.get())
        bytesize = int(bytesize_entry.get())
        timeout = float(timeout_entry.get())
        unit_id = int(unitid_entry.get())

        endpoint = str(endpoint_entry.get()).strip()
        namespace_uri = str(namespace_entry.get()).strip()

        if not endpoint.startswith("opc.tcp://"):
            endpoint = "opc.tcp://127.0.0.1:4840"

        if not namespace_uri:
            namespace_uri = "http://sipomega.com/opcua/"

        # --- Conexión Modbus ---
        print(f"\n🔌 Iniciando Modbus en {port} ({baudrate}bps, paridad={parity})...")
        modbus = ModbusSerialClient(
            method='rtu',
            port=port,
            baudrate=baudrate,
            parity=parity,
            stopbits=stopbits,
            bytesize=bytesize,
            timeout=timeout
        )

        if not modbus.connect():
            messagebox.showerror("Error", "No se pudo conectar al dispositivo Modbus.")
            estado_var.set("❌ Error de conexión Modbus")
            bloquear_campos(False)
            return

        print("✅ Conexión Modbus establecida correctamente.")

        # ---------------- OPC UA ----------------
        server = Server()
        server.set_endpoint(endpoint)
        try:
            idx = server.register_namespace(namespace_uri)
        except Exception as e:
            print(f"⚠️ Error registrando namespace: {e}")
            idx = 2

        sensores = server.nodes.objects.add_object(idx, "Sensores")

        # --- Crear variables OPC UA UNA VEZ por cada tag ---
        for tag in tags_config:
            nombre = tag["nombre"].get().strip()
            tipo = tag["tipo"].get().strip()
            if not nombre:
                nombre = f"TAG_{tags_config.index(tag)+1}"

            if tipo == "Presión":
                tag["opc_psi"] = sensores.add_variable(idx, f"{nombre}_PSI", 0.0)
                tag["opc_kg"] = sensores.add_variable(idx, f"{nombre}_KGCM2", 0.0)
                tag["opc_psi"].set_writable()
                tag["opc_kg"].set_writable()
            elif tipo == "Temperatura":
                tag["opc_c"] = sensores.add_variable(idx, f"{nombre}_C", 0.0)
                tag["opc_f"] = sensores.add_variable(idx, f"{nombre}_F", 0.0)
                tag["opc_c"].set_writable()
                tag["opc_f"].set_writable()
            else:
                tag["opc_var"] = sensores.add_variable(idx, nombre, 0.0)
                tag["opc_var"].set_writable()

        server.start()
        print(f"✅ Servidor OPC UA iniciado en {endpoint}")

        # --- Prepara CSV (crea header si no existe) ---
        csv_file = "registro_datos.csv"
        if not os.path.exists(csv_file) or os.path.getsize(csv_file) == 0:
            with open(csv_file, "a") as f:
                f.write("timestamp,tag,valor_psi_or_c,valor_kgcm2_or_f\n")

        # --- Determinar max register necesario ---
        try:
            max_addr = max(int(t["direccion"].get()) for t in tags_config) if tags_config else 0
            # solicitar al menos max_addr+1 registros (pero no más de 125)
            request_count = min(max(max_addr + 1, 1), 125)
        except Exception:
            request_count = 20

        # --- Bucle de adquisición ---
        contador = 0
        while sistema_activo:
            contador += 1
            print(f"\n📡 Ciclo de lectura #{contador}")

            if not modbus.is_socket_open():
                print("⚠️ Reintentando conexión Modbus...")
                modbus.connect()

            try:
                rr = modbus.read_input_registers(address=0, count=request_count, unit=unit_id)
            except Exception as e:
                print(f"⚠️ Excepción leyendo Modbus: {e}")
                rr = None

            if rr is None or hasattr(rr, "isError") and rr.isError():
                print(f"⚠️ Error al leer registros Modbus: {rr}")
            else:
                regs = rr.registers
                for tag in tags_config:
                    nombre = tag["nombre"].get().strip() or f"TAG_{tags_config.index(tag)+1}"
                    try:
                        addr_text = tag["direccion"].get().strip()
                        if addr_text == "":
                            raise ValueError("Dirección vacía")
                        addr = int(addr_text)
                        if addr < 0 or addr >= len(regs):
                            raise IndexError(f"Dirección {addr} fuera de rango (0..{len(regs)-1})")

                        raw_value = regs[addr]

                        # mA (asumiendo raw 400..2000 corresponde a 4..20 mA)
                        mA_value = ((raw_value - 400.0) * 16.0 / 1600.0) + 4.0
                        tag["mA"].set(f"{mA_value:.2f}")

                        # conversión lineal a valor físico usando rango user
                        rango_min = float(tag["min"].get())
                        rango_max = float(tag["max"].get())
                        valor_real = ((raw_value - 400.0) * (rango_max - rango_min) / 1600.0) + rango_min

                        tipo = tag["tipo"].get().strip()

                        if tipo == "Presión":
                            # publicar PSI y KG/CM2
                            if tag.get("opc_psi") is not None:
                                tag["opc_psi"].set_value(float(valor_real))
                            if tag.get("opc_kg") is not None:
                                tag["opc_kg"].set_value(float(valor_real * 0.07))
                            print(f"{nombre}: {valor_real:.3f} psi | {valor_real*0.07:.3f} kg/cm2")

                            # guardar CSV: psi, kg/cm2
                            with open(csv_file, "a") as f:
                                f.write(f"{datetime.datetime.now():%H:%M:%S},{nombre},{valor_real:.6f},{valor_real*0.07:.6f}\n")

                        elif tipo == "Temperatura":
                            # publicar °C y °F
                            if tag.get("opc_c") is not None:
                                tag["opc_c"].set_value(float(valor_real))
                            if tag.get("opc_f") is not None:
                                tag["opc_f"].set_value(float((valor_real * 9.0/5.0) + 32.0))
                            print(f"{nombre}: {valor_real:.3f} °C | {(valor_real*9.0/5.0+32):.3f} °F")

                            # guardar CSV: C, F
                            with open(csv_file, "a") as f:
                                f.write(f"{datetime.datetime.now():%H:%M:%S},{nombre},{valor_real:.6f},{(valor_real*9.0/5.0+32):.6f}\n")

                        else:
                            # fallback: publica valor único
                            if tag.get("opc_var") is not None:
                                tag["opc_var"].set_value(float(valor_real))
                            print(f"{nombre}: {valor_real:.3f}")
                            with open(csv_file, "a") as f:
                                f.write(f"{datetime.datetime.now():%H:%M:%S},{nombre},{valor_real:.6f},\n")

                    except Exception as ex:
                        print(f"⚠️ Error en tag '{nombre}': {ex}")

            time.sleep(5)

    except Exception as e:
        print(f"💥 Error general: {e}")
        estado_var.set("⚠️ Error en ejecución")
        bloquear_campos(False)

    finally:
        try:
            if modbus:
                modbus.close()
            if server:
                server.stop()
            print("✅ Sistema detenido correctamente.")
            estado_var.set("🔴 Sistema detenido")
        except Exception:
            pass
        bloquear_campos(False)


# ---------------- Control y utilidades ----------------
def detener_sistema():
    global sistema_activo
    sistema_activo = False
    print("\n🛑 Deteniendo sistema...")

def bloquear_campos(bloquear=True):
    estado = "disabled" if bloquear else "normal"
    for e in campos_editables:
        try:
            e.config(state=estado)
        except Exception:
            pass
    # bloquear los widgets de tags
    for tag in tags_config:
        w = tag.get("widgets", {})
        for key in w:
            try:
                w[key].config(state=estado)
            except Exception:
                # algunos widgets como Label no tienen 'state' modificable; ignorar
                pass

# ---------------- Gestión de tags en GUI ----------------
def agregar_tag():
    name_var = tk.StringVar()
    addr_var = tk.StringVar()
    min_var = tk.StringVar(value="0")
    max_var = tk.StringVar(value="100")
    tipo_var = tk.StringVar(value="Presión")
    ma_var = tk.StringVar(value="0.0")

    fila = len(tags_config) + 1

    name_entry = tk.Entry(frame_tags, textvariable=name_var, width=20)
    name_entry.grid(row=fila, column=0, padx=2, pady=3)

    addr_entry = tk.Entry(frame_tags, textvariable=addr_var, width=8)
    addr_entry.grid(row=fila, column=1, padx=2, pady=3)

    min_entry = tk.Entry(frame_tags, textvariable=min_var, width=10)
    min_entry.grid(row=fila, column=2, padx=2, pady=3)

    max_entry = tk.Entry(frame_tags, textvariable=max_var, width=10)
    max_entry.grid(row=fila, column=3, padx=2, pady=3)

    tipo_menu = tk.OptionMenu(frame_tags, tipo_var, "Presión", "Temperatura")
    tipo_menu.config(width=12)
    tipo_menu.grid(row=fila, column=4, padx=2, pady=3)

    ma_label = tk.Label(frame_tags, textvariable=ma_var, width=12, bg="#e0e0e0")
    ma_label.grid(row=fila, column=5, padx=2, pady=3)

    tags_config.append({
        "nombre": name_var,
        "direccion": addr_var,
        "min": min_var,
        "max": max_var,
        "tipo": tipo_var,
        "mA": ma_var,
        "widgets": {
            "name_entry": name_entry,
            "addr_entry": addr_entry,
            "min_entry": min_entry,
            "max_entry": max_entry,
            "tipo_menu": tipo_menu,
            "ma_label": ma_label
        },
        # placeholders para variables OPC
        "opc_psi": None, "opc_kg": None, "opc_c": None, "opc_f": None, "opc_var": None
    })

# ---------------- Interfaz gráfica ----------------
root = tk.Tk()
root.title("SIPOMEGA | Modbus ↔ OPC UA")
root.geometry("1000x640")
root.configure(bg="#f5f5f5")

main_frame = tk.Frame(root, bg="#d9e2e3")
main_frame.pack(padx=12, pady=2, fill="x")

# --- Columna Modbus ---
frame_modbus = tk.LabelFrame(main_frame, text="⚙️ Configuración Modbus", bg="#f5f5f5", padx=10, pady=10)
frame_modbus.grid(row=0, column=0, sticky="nsew", padx=8, pady=8)

def campo_modbus(label, default):
    tk.Label(frame_modbus, text=label, bg="#f5f5f5").pack(anchor="w")
    e = tk.Entry(frame_modbus)
    e.insert(0, default)
    e.pack(pady=2)
    return e

port_entry = campo_modbus("Puerto:", "COM15")
baudrate_entry = campo_modbus("Baudrate:", "9600")
parity_var = tk.StringVar(value="N")
tk.Label(frame_modbus, text="Paridad (N/E/O):", bg="#f5f5f5").pack(anchor="w")
tk.Entry(frame_modbus, textvariable=parity_var).pack(pady=2)
stopbits_entry = campo_modbus("Stop bits:", "1")
bytesize_entry = campo_modbus("Bytesize:", "8")
timeout_entry = campo_modbus("Timeout (s):", "3")
unitid_entry = campo_modbus("Unit ID:", "1")

# --- Columna OPC UA ---
frame_opc = tk.LabelFrame(main_frame, text="🌐 Configuración OPC UA", bg="#f5f5f5", padx=10, pady=10)
frame_opc.grid(row=0, column=1, sticky="nsew", padx=8, pady=8)

def campo_opc(label, default):
    tk.Label(frame_opc, text=label, bg="#f5f5f5").pack(anchor="w")
    e = tk.Entry(frame_opc, width=36)
    e.insert(0, default)
    e.pack(pady=2)
    return e

endpoint_entry = campo_opc("Endpoint:", "opc.tcp://192.168.0.183:49320")
namespace_entry = campo_opc("Namespace URI:", "http://sipomega.com/opcua/")

# --- Columna controles ---
frame_botones = tk.LabelFrame(main_frame, text="🔘 Control", bg="#f5f5f5", padx=10, pady=10)
frame_botones.grid(row=0, column=2, sticky="nsew", padx=8, pady=8)

# logo opcional
try:
    logo_img = Image.open("logo.png")
    logo_img = logo_img.resize((120, 90))
    logo_tk = ImageTk.PhotoImage(logo_img)
    tk.Label(frame_botones, image=logo_tk, bg="#f5f5f5").pack(pady=6)
except Exception:
    tk.Label(frame_botones, text="SIPOMEGA", font=("Arial", 14, "bold"), bg="#f5f5f5").pack(pady=6)

estado_var = tk.StringVar(value="🔴 Sistema detenido")
tk.Label(frame_botones, textvariable=estado_var, font=("Arial", 11, "bold"), bg="#f5f5f5").pack(pady=6)

tk.Button(frame_botones, text="▶️ Iniciar Sistema",
          command=lambda: threading.Thread(target=iniciar_sistema, daemon=True).start(),
          bg="#4CAF50", fg="white", font=("Arial", 11, "bold"), width=18).pack(pady=6)

tk.Button(frame_botones, text="⏹️ Detener Sistema",
          command=detener_sistema,
          bg="#E53935", fg="white", font=("Arial", 11, "bold"), width=18).pack(pady=6)

# versión
frame_version = tk.LabelFrame(main_frame, text="🔘 Versión", bg="#f5f5f5", padx=10, pady=10)
frame_version.grid(row=0, column=3, sticky="nsew", padx=8, pady=8)
tk.Label(frame_version, text="OPC UA Python\nV1\nDAQ\nSIPOMEGA", font=("Arial", 12, "bold"), bg="#f5f5f5").pack()

# --- Sección tags (abajo) ---
frame_tags = tk.LabelFrame(root, text="🧾 Configuración de Tags Modbus", bg="#f5f5f5", padx=10, pady=8)
frame_tags.pack(fill="x", padx=2, pady=6)

headers = ["Nombre del Tag", "Dirección", "Rango Mínimo", "Rango Máximo", "Tipo", "Lectura (mA)"]
for i, h in enumerate(headers):
    tk.Label(frame_tags, text=h, bg="#d0d0d0", width=18, font=("Arial", 10, "bold")).grid(row=0, column=i, padx=2, pady=2)

tk.Button(frame_tags, text="➕ Agregar Tag", command=agregar_tag, bg="#43A047", fg="white").grid(row=99, column=0, pady=6)

# campos editables (para bloquear)
campos_editables = [
    port_entry, baudrate_entry, stopbits_entry, bytesize_entry,
    timeout_entry, unitid_entry, endpoint_entry, namespace_entry
]

root.mainloop()
