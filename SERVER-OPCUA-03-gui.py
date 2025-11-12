import datetime
import threading
from opcua import Server
from pymodbus.client.sync import ModbusSerialClient
import tkinter as tk
from tkinter import messagebox
from PIL import Image, ImageTk
import time

# Variables globales
sistema_activo = False
tags_config = []

def iniciar_sistema():
    global sistema_activo

    try:
        bloquear_campos(True)
        sistema_activo = True
        estado_var.set("🟢 Sistema corriendo")

        # --- Obtener configuración desde GUI ---
        port = str(port_entry.get())
        baudrate = int(baudrate_entry.get())
        parity = str(parity_var.get())
        stopbits = int(stopbits_entry.get())
        bytesize = int(bytesize_entry.get())
        timeout = float(timeout_entry.get())
        unit_id = int(unitid_entry.get())

        endpoint = str(endpoint_entry.get()).strip()
        namespace_uri = str(namespace_entry.get()).strip()

        if not endpoint.startswith("opc.tcp://"):
            endpoint = "opc.tcp://192.168.0.183:4840"

        if not namespace_uri:
            namespace_uri = "http://sipomega.com/opcua/"

        # --- Conexión Modbus ---
        print(f"\n🔌 Iniciando Modbus en {port} ({baudrate}bps, {parity})...")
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

        # --- Servidor OPC UA ---
        server = Server()
        server.set_endpoint(endpoint)
        try:
            idx = server.register_namespace(namespace_uri)
        except Exception as e:
            print(f"⚠️ Error registrando namespace: {e}")
            idx = 2

        sensores = server.nodes.objects.add_object(idx, "Sensores")

        for tag in tags_config:
            nombre = tag["nombre"].get()
            tag["opc_var"] = sensores.add_variable(idx, nombre, 0.0)
            tag["opc_var"].set_writable()

        server.start()
        print(f"✅ Servidor OPC UA iniciado en {endpoint}")

        contador = 0

        # Crear archivo CSV si no existe
        with open("registro_datos.csv", "a") as f:
            f.write("timestamp,tag,valor\n")

        # --- Bucle principal ---
        

        while sistema_activo:
            contador += 1
            print(f"\n📡 Ciclo de lectura #{contador}")    

            if not modbus.is_socket_open():
                print("⚠️ Reintentando conexión Modbus...")
                modbus.connect()    

            rr = modbus.read_input_registers(address=0, count=20, unit=unit_id)
            if rr.isError():
                print(f"⚠️ Error al leer registros Modbus: {rr}")
            else:
                for tag in tags_config:
                    try:
                        addr = int(tag["direccion"].get())
                        raw_value = rr.registers[addr]

                        # Conversión lineal a valor real
                        rango_min = float(tag["min"].get())
                        rango_max = float(tag["max"].get())
                        valor_real = ((raw_value - 400) * (rango_max - rango_min) / (2000 - 400)) + rango_min

                        tag["opc_var"].set_value(valor_real)
                        tag["mA"].set(round((raw_value / 1000) * 10, 2))



                        lectura_txt = (f"[{datetime.datetime.now():%H:%M:%S}] "
                               f"{tag['nombre'].get()},{valor_real} | "  )
                        print(lectura_txt)

                        # Guardar en CSV
                        with open("registro_datos.csv", "a") as f:
                            f.write(f"{datetime.datetime.now()},{tag['nombre'].get()},{valor_real}\n")

                    except Exception as e:
                        print(f"⚠️ Error en tag {tag['nombre'].get()}: {e}")

            time.sleep(5)

    except Exception as e:
        print(f"💥 Error general: {e}")
        estado_var.set("⚠️ Error en ejecución")
        bloquear_campos(False)

    finally:
        try:
            modbus.close()
            server.stop()
            print("✅ Sistema detenido correctamente.")
            estado_var.set("🔴 Sistema detenido")
        except:
            pass
        bloquear_campos(False)


def detener_sistema():
    global sistema_activo
    sistema_activo = False
    print("\n🛑 Deteniendo sistema...")

def bloquear_campos(bloquear=True):
    estado = "disabled" if bloquear else "normal"
    for e in campos_editables:
        e.config(state=estado)
    for tag in tags_config:
        for campo in [tag["nombre_entry"], tag["dir_entry"], tag["min"], tag["max"]]:
            campo.config(state=estado)


def agregar_tag():
    nombre = tk.StringVar()
    direccion = tk.StringVar()
    min_rango = tk.StringVar()
    max_rango = tk.StringVar()
    valor_ma = tk.StringVar(value="0.0")

    fila = len(tags_config) + 1

    nombre_entry = tk.Entry(frame_tags, textvariable=nombre, width=20)
    nombre_entry.grid(row=fila, column=0)
    dir_entry = tk.Entry(frame_tags, textvariable=direccion, width=10)
    dir_entry.grid(row=fila, column=1)
    min_entry = tk.Entry(frame_tags, textvariable=min_rango, width=10)
    min_entry.grid(row=fila, column=2)
    max_entry = tk.Entry(frame_tags, textvariable=max_rango, width=10)
    max_entry.grid(row=fila, column=3)
    ma_label = tk.Label(frame_tags, textvariable=valor_ma, width=10, bg="#e0e0e0")
    ma_label.grid(row=fila, column=4)

    tags_config.append({
        "nombre": nombre,
        "direccion": direccion,
        "min": min_entry,
        "max": max_entry,
        "mA": valor_ma,
        "nombre_entry": nombre_entry,
        "dir_entry": dir_entry
    })


# ---------- INTERFAZ ----------
root = tk.Tk()
root.title("SIPOMEGA | Modbus ↔ OPC UA")
root.geometry("950x600")
root.configure(bg="#f5f5f5")

main_frame = tk.Frame(root, bg="#f5f5f5")
main_frame.pack(padx=15, pady=15)

# --- Columna 1: MODBUS ---
frame_modbus = tk.LabelFrame(main_frame, text="⚙️ Configuración Modbus", bg="#f5f5f5", padx=10, pady=10)
frame_modbus.grid(row=0, column=0, sticky="nsew", padx=10, pady=10)

def campo_modbus(label, default):
    tk.Label(frame_modbus, text=label, bg="#f5f5f5").pack()
    e = tk.Entry(frame_modbus)
    e.insert(0, default)
    e.pack(pady=2)
    return e

port_entry = campo_modbus("Puerto:", "COM15")
baudrate_entry = campo_modbus("Baudrate:", "9600")
parity_var = tk.StringVar(value="N")
tk.Label(frame_modbus, text="Paridad (N/E/O):", bg="#f5f5f5").pack()
tk.Entry(frame_modbus, textvariable=parity_var).pack(pady=2)
stopbits_entry = campo_modbus("Stop bits:", "1")
bytesize_entry = campo_modbus("Bytesize:", "8")
timeout_entry = campo_modbus("Timeout (s):", "3")
unitid_entry = campo_modbus("Unit ID:", "1")

# --- Columna 2: OPC UA ---
frame_opc = tk.LabelFrame(main_frame, text="🌐 Configuración OPC UA", bg="#f5f5f5", padx=10, pady=10)
frame_opc.grid(row=0, column=1, sticky="nsew", padx=10, pady=10)

def campo_opc(label, default):
    tk.Label(frame_opc, text=label, bg="#f5f5f5").pack()
    e = tk.Entry(frame_opc)
    e.insert(0, default)
    e.pack(pady=2)
    return e

endpoint_entry = campo_opc("Endpoint:", "opc.tcp://192.168.0.183:49320")
namespace_entry = campo_opc("Namespace URI:", "http://sipomega.com/opcua/")

# --- Columna 3: CONTROLES ---
frame_botones = tk.LabelFrame(main_frame, text="🔘 Control", bg="#f5f5f5", padx=10, pady=10)
frame_botones.grid(row=0, column=2, sticky="nsew", padx=10, pady=10)

try:
    logo_img = Image.open("logo.png")
    logo_img = logo_img.resize((130, 95))
    logo_tk = ImageTk.PhotoImage(logo_img)
    tk.Label(frame_botones, image=logo_tk, bg="#f5f5f5").pack(pady=10)
except:
    tk.Label(frame_botones, text="SIPOMEGA", font=("Arial", 16, "bold"), bg="#f5f5f5").pack(pady=10)

estado_var = tk.StringVar(value="🔴 Sistema detenido")
tk.Label(frame_botones, textvariable=estado_var, font=("Arial", 11, "bold"), bg="#f5f5f5").pack(pady=10)

tk.Button(frame_botones, text="▶️ Iniciar Sistema",
          command=lambda: threading.Thread(target=iniciar_sistema, daemon=True).start(),
          bg="#4CAF50", fg="white", font=("Arial", 11, "bold"), width=20).pack(pady=5)

tk.Button(frame_botones, text="⏹️ Detener Sistema",
          command=detener_sistema,
          bg="#E53935", fg="white", font=("Arial", 11, "bold"), width=20).pack(pady=5)

# --- Columna 4: CONTROL DE VERSIONES --- 
frame_version = tk.LabelFrame(main_frame, text="🔘 Version", bg="#f5f5f5", padx=10, pady=10) 
frame_version.grid(row=0, column=3, sticky="nsew", padx=10, pady=110) 
tk.Label(frame_version, text="OPC UA Python \n V1 \n DAQ \n SIOPMEGA ", font=("Arial", 16, "bold"), bg="#f5f5f5").pack(pady=10)



# --- SECCIÓN DE TAGS ---
frame_tags = tk.LabelFrame(root, text="🧾 Configuración de Tags Modbus", bg="#f5f5f5", padx=10, pady=10)
frame_tags.pack(padx=15, pady=10)

headers = ["Nombre del Tag", "Dirección", "Rango Mínimo", "Rango Máximo", "Lectura (mA)"]
for i, h in enumerate(headers):
    tk.Label(frame_tags, text=h, bg="#d0d0d0", width=18, font=("Arial", 10, "bold")).grid(row=0, column=i)

tk.Button(frame_tags, text="➕ Agregar Tag", command=agregar_tag, bg="#43A047", fg="white").grid(row=99, column=0, pady=5)

campos_editables = [
    port_entry, baudrate_entry, stopbits_entry, bytesize_entry,
    timeout_entry, unitid_entry, endpoint_entry, namespace_entry
]

root.mainloop()
