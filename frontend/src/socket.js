import { io } from "socket.io-client";

let socket = null;

export function getSocket() {
	if (socket) return socket;
	let host = window.location.origin;
	if (window.developer_mode) {
		const parts = host.split(":");
		host = `${parts[0]}:${parts[1]}:${window.socketio_port || 9000}`;
	}
	socket = io(`${host}/${window.sitename}`, { withCredentials: true, reconnectionAttempts: 5 });
	return socket;
}

export function onEvent(event, handler) {
	const s = getSocket();
	s.on(event, handler);
	return () => s.off(event, handler);
}

export function subscribeDoc(doctype, name) {
	const s = getSocket();
	const join = () => s.emit("doc_subscribe", doctype, name);
	join();
	s.on("connect", join);
	return () => {
		s.emit("doc_unsubscribe", doctype, name);
		s.off("connect", join);
	};
}
