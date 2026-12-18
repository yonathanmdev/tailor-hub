# Sourced from windows/fetch.sh. The compiler is unpacked only at build time.
while read -r digest url; do
    get "$url" "$digest"
done < "$script_dir/native/inputs.txt"
